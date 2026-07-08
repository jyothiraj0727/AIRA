from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from regression_agent.regression.generator import GeneratedJavaTest, generate_java_test
from regression_agent.reports.junit import write_junit


COPY_IGNORE_DIRS = {
    ".git",
    ".regression-intel",
    ".regression-agent-state",
    "target",
    "build",
    "node_modules",
    ".gradle",
    "__pycache__",
}

H2_DEPENDENCY = """
		<dependency>
			<groupId>com.h2database</groupId>
			<artifactId>h2</artifactId>
			<scope>test</scope>
		</dependency>
"""

TEST_PROPERTIES = {
    "order-service": """spring.application.name=order-service
spring.datasource.url=jdbc:h2:mem:order_test;MODE=MySQL;DB_CLOSE_DELAY=-1;DB_CLOSE_ON_EXIT=FALSE
spring.datasource.driver-class-name=org.h2.Driver
spring.datasource.username=sa
spring.datasource.password=
spring.jpa.hibernate.ddl-auto=create-drop
spring.jpa.database-platform=org.hibernate.dialect.H2Dialect
spring.jpa.properties.hibernate.dialect=org.hibernate.dialect.H2Dialect
spring.kafka.listener.auto-startup=false
spring.kafka.bootstrap-servers=localhost:9092
spring.kafka.admin.auto-create=false
spring.kafka.producer.bootstrap-servers=localhost:9092
spring.kafka.topic.name=order_topics
spring.kafka.create-order-topic.name=create_order_topic
eureka.client.enabled=false
spring.cloud.discovery.enabled=false
management.zipkin.tracing.export.enabled=false
spring.data.redis.repositories.enabled=false
spring.redis.host=localhost
spring.redis.port=6379
spring.paypal.client-id=test
spring.paypal.client-secret=test
paypal.base.url=http://localhost
paypal.mode=sandbox
""",
    "payment-service": """spring.application.name=payment-service
spring.datasource.url=jdbc:h2:mem:payment_test;MODE=MySQL;DB_CLOSE_DELAY=-1;DB_CLOSE_ON_EXIT=FALSE
spring.datasource.driver-class-name=org.h2.Driver
spring.datasource.username=sa
spring.datasource.password=
spring.jpa.hibernate.ddl-auto=create-drop
spring.jpa.database-platform=org.hibernate.dialect.H2Dialect
spring.jpa.properties.hibernate.dialect=org.hibernate.dialect.H2Dialect
spring.kafka.listener.auto-startup=false
spring.kafka.bootstrap-servers=localhost:9092
spring.kafka.admin.auto-create=false
spring.kafka.consumer.bootstrap-servers=localhost:9092
spring.kafka.consumer.group-id=payment
spring.kafka.consumer.auto-offset-reset=earliest
spring.kafka.consumer.key-deserializer=org.apache.kafka.common.serialization.StringDeserializer
spring.kafka.consumer.value-deserializer=org.springframework.kafka.support.serializer.JsonDeserializer
spring.kafka.consumer.properties.spring.json.trusted.packages=*
spring.kafka.order-topic.name=create_order_topic
eureka.client.enabled=false
spring.cloud.discovery.enabled=false
management.zipkin.tracing.export.enabled=false
spring.data.redis.repositories.enabled=false
spring.redis.host=localhost
spring.redis.port=6379
""",
    "product-service": """spring.application.name=product-service
spring.profiles.active=test
spring.datasource.url=jdbc:h2:mem:product_test;MODE=MySQL;NON_KEYWORDS=VALUE;DB_CLOSE_DELAY=-1;DB_CLOSE_ON_EXIT=FALSE
spring.datasource.driver-class-name=org.h2.Driver
spring.datasource.username=sa
spring.datasource.password=
spring.jpa.hibernate.ddl-auto=create-drop
spring.jpa.database-platform=org.hibernate.dialect.H2Dialect
spring.jpa.properties.hibernate.dialect=org.hibernate.dialect.H2Dialect
spring.kafka.listener.auto-startup=false
spring.kafka.bootstrap-servers=localhost:9092
spring.kafka.admin.auto-create=false
spring.kafka.producer.bootstrap-servers=localhost:9092
spring.kafka.consumer.bootstrap-servers=localhost:9092
spring.kafka.consumer.group-id=product
spring.kafka.consumer.auto-offset-reset=earliest
spring.kafka.consumer.key-deserializer=org.apache.kafka.common.serialization.StringDeserializer
spring.kafka.consumer.value-deserializer=org.springframework.kafka.support.serializer.JsonDeserializer
spring.kafka.consumer.properties.spring.json.trusted.packages=*
spring.kafka.topic.name=product_topics
spring.kafka.create-order-topic.name=create_order_topic
eureka.client.enabled=false
spring.cloud.discovery.enabled=false
management.zipkin.tracing.export.enabled=false
spring.data.redis.repositories.enabled=false
spring.redis.host=localhost
spring.redis.port=6379
cloudinary.cloud-name=test-cloud
cloudinary.cloud_name=test-cloud
cloudinary.api-key=test-key
cloudinary.api-secret=test-secret
""",
    "email-service": """spring.application.name=email-service
spring.profiles.active=test
spring.mail.host=localhost
spring.mail.port=2525
spring.mail.username=test
spring.mail.password=test
spring.kafka.listener.auto-startup=false
spring.kafka.bootstrap-servers=localhost:9092
spring.kafka.admin.auto-create=false
spring.kafka.consumer.bootstrap-servers=localhost:9092
spring.kafka.consumer.group-id=email
spring.kafka.consumer.auto-offset-reset=earliest
spring.kafka.consumer.key-deserializer=org.apache.kafka.common.serialization.StringDeserializer
spring.kafka.consumer.value-deserializer=org.springframework.kafka.support.serializer.JsonDeserializer
spring.kafka.consumer.properties.spring.json.trusted.packages=*
spring.kafka.order-topic.name=order_topics
eureka.client.enabled=false
spring.cloud.discovery.enabled=false
management.zipkin.tracing.export.enabled=false
""",
}


def _find_test_file(repo: Path, test_id: str) -> Path | None:
    for suffix in [".java", ".kt", ".groovy", ".py", ".ts", ".js"]:
        matches = list(repo.rglob(f"{test_id}{suffix}"))
        if matches:
            return matches[0]
    return None


def _detect_runner(repo: Path, requested: str) -> str:
    if requested != "external":
        return requested
    if (repo / "package.json").exists():
        return "npm"
    if (repo / "pom.xml").exists() or list(repo.glob("*/pom.xml")):
        return "maven"
    if (repo / "build.gradle").exists() or (repo / "build.gradle.kts").exists():
        return "gradle"
    return "dry_run"


def _run_command(command: list[str], cwd: Path) -> tuple[str, str, int]:
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True)
    return result.stdout, result.stderr, result.returncode


def _ignore_copy(directory: str, names: list[str]) -> set[str]:
    return {name for name in names if name in COPY_IGNORE_DIRS or name.endswith(".pyc")}


def _copy_repo_to_temp(repo_path: Path, temp_root: Path) -> Path:
    temp_repo = temp_root / repo_path.name
    shutil.copytree(repo_path, temp_repo, ignore=_ignore_copy)
    return temp_repo


def _module_root_for_test_file(repo_path: Path, test_file: Path) -> Path:
    return next((parent for parent in test_file.parents if (parent / "pom.xml").exists()), repo_path)


def _ensure_h2_dependency(module_root: Path) -> None:
    pom = module_root / "pom.xml"
    if not pom.exists():
        return
    text = pom.read_text(encoding="utf-8")
    if "com.h2database" in text or "<dependencies>" not in text:
        return
    start = text.find("<dependencies>")
    end = text.find("</dependencies>", start)
    if end == -1:
        return
    pom.write_text(text[:end] + H2_DEPENDENCY + text[end:], encoding="utf-8")


def _write_test_properties(module_root: Path) -> None:
    module_name = module_root.name
    properties = TEST_PROPERTIES.get(module_name)
    if not properties:
        return
    target = module_root / "src/test/resources/application.properties"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(properties, encoding="utf-8")


def _prepare_temp_maven_module(module_root: Path) -> None:
    wrapper = module_root / "mvnw"
    if wrapper.exists():
        wrapper.chmod(wrapper.stat().st_mode | 0o111)
    _ensure_h2_dependency(module_root)
    _write_test_properties(module_root)


def _maven_command(cwd: Path, test_id: str) -> list[str] | None:
    executable = "./mvnw" if (cwd / "mvnw").exists() else shutil.which("mvn")
    if not executable:
        return None
    return [str(executable), "test", f"-Dtest={test_id}"]


def _run_maven_in_temp(repo_path: Path, test_file: Path | None, test_id: str, generated: GeneratedJavaTest | None) -> tuple[str, str, int, dict[str, Any]]:
    with tempfile.TemporaryDirectory(prefix="regression-agent-") as temp_dir:
        temp_repo = _copy_repo_to_temp(repo_path, Path(temp_dir))
        if generated:
            temp_test_file = temp_repo / generated.relative_test_file
            temp_test_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(generated.state_file, temp_test_file)
        elif test_file:
            temp_test_file = temp_repo / test_file.relative_to(repo_path)
        else:
            return "", "missing test file", 1, {"temporary_workspace": "not_created"}

        cwd = _module_root_for_test_file(temp_repo, temp_test_file)
        _prepare_temp_maven_module(cwd)
        command = _maven_command(cwd, test_id)
        if not command:
            return "", "maven_not_available", 127, {"temporary_workspace": "deleted", "temp_module": str(cwd.relative_to(temp_repo))}
        stdout, stderr, code = _run_command(command, cwd)
        metadata = {
            "command": " ".join(command),
            "temp_module": str(cwd.relative_to(temp_repo)),
            "temporary_workspace": "deleted",
            "source_repo_written": False,
        }
        return stdout, stderr, code, metadata


def run_selected(
    selected_tests: dict[str, Any],
    repo: str | Path = ".",
    dry_run: bool = False,
    out: str | Path = "regression-results.json",
    generated_root: str | Path | None = None,
) -> dict[str, Any]:
    repo_path = Path(repo).resolve()
    out_path = Path(out)
    generated_root = Path(generated_root) if generated_root is not None else out_path.parent / "generated-tests"
    results: list[dict[str, Any]] = []
    for test in selected_tests.get("tests", []):
        test_id = test["test_id"]
        runner = _detect_runner(repo_path, test.get("runner", "dry_run"))
        if dry_run or runner == "dry_run":
            results.append({**test, "status": "skipped", "reason": "dry_run" if dry_run else test.get("reason", "dry_run"), "duration_ms": 0})
            continue

        test_file = _find_test_file(repo_path, test_id)
        generated: GeneratedJavaTest | None = None
        if not test_file and runner == "maven":
            generated = generate_java_test(test, repo_path, generated_root)
        if not test_file and not generated:
            results.append({**test, "status": "generated_proposal", "reason": "generated_or_missing", "duration_ms": 0})
            continue

        if runner == "maven":
            stdout, stderr, code, metadata = _run_maven_in_temp(repo_path, test_file, test_id, generated)
            result = {
                **test,
                **metadata,
                "status": "passed" if code == 0 else "failed",
                "stdout": stdout[-4000:],
                "stderr": stderr[-4000:],
                "exit_code": code,
            }
            if generated:
                result.update(
                    {
                        "generated": True,
                        "generated_test_file": str(generated.state_file),
                        "generated_relative_test_file": str(generated.relative_test_file),
                    }
                )
            results.append(result)
            continue
        elif runner == "gradle":
            cwd = next((parent for parent in test_file.parents if (parent / "build.gradle").exists() or (parent / "build.gradle.kts").exists()), repo_path)  # type: ignore[union-attr]
            executable = "./gradlew" if (cwd / "gradlew").exists() else shutil.which("gradle")
            if not executable:
                results.append({**test, "status": "not_runnable", "reason": "gradle_not_available", "duration_ms": 0})
                continue
            command = [str(executable), "test", "--tests", test_id]
        elif runner == "npm":
            cwd = next((parent for parent in test_file.parents if (parent / "package.json").exists()), repo_path)  # type: ignore[union-attr]
            executable = shutil.which("npm")
            if not executable:
                results.append({**test, "status": "not_runnable", "reason": "npm_not_available", "duration_ms": 0})
                continue
            command = [str(executable), "test", "--", "--testNamePattern", test_id]
        else:
            results.append({**test, "status": "not_runnable", "reason": "unsupported_runner", "duration_ms": 0})
            continue

        stdout, stderr, code = _run_command(command, cwd)  # type: ignore[possibly-undefined]
        results.append({**test, "status": "passed" if code == 0 else "failed", "stdout": stdout[-4000:], "stderr": stderr[-4000:], "exit_code": code})

    payload = {
        "run_id": selected_tests.get("run_id"),
        "trigger": selected_tests.get("trigger", "pr"),
        "tests": results,
        "summary": {
            "passed": sum(1 for result in results if result["status"] == "passed"),
            "failed": sum(1 for result in results if result["status"] == "failed"),
            "skipped": sum(1 for result in results if result["status"] == "skipped"),
            "not_runnable": sum(1 for result in results if result["status"] == "not_runnable"),
            "generated_proposal": sum(1 for result in results if result["status"] == "generated_proposal"),
        },
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_junit(payload, out_path.with_name("junit.xml"))
    return payload
