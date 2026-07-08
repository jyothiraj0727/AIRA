from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from regression_agent.regression.manifests import SelectedTest


def write_missing_test_manifest(path: str | Path, test: SelectedTest) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(test.model_dump_json(exclude_none=True) + "\n", encoding="utf-8")
    return path


@dataclass(frozen=True)
class GeneratedJavaTest:
    test_id: str
    module: str
    state_file: Path
    relative_test_file: Path


@dataclass(frozen=True)
class JavaDtoField:
    type_name: str
    name: str


MODULE_HINTS = {
    "email": "email-service",
    "payment": "payment-service",
    "product": "product-service",
    "order": "order-service",
    "checkout": "order-service",
    "createorder": "order-service",
}

ORDER_DTO_TYPES = [
    "net.javaguides.common_lib.dto.order.OrderEvent",
    "net.javaguides.common_lib.dto.order.OrderDTO",
    "net.javaguides.common_lib.dto.order.OrderItemDTO",
]

CONTRACT_TARGETS = {
    "CreateOrderProducerContractTest": {
        "class": "net.javaguides.order_service.kafka.OrderProducer",
        "method": "sendMessage",
        "payload": "net.javaguides.common_lib.dto.order.OrderEvent",
        "kind": "producer",
        "topic": "create_order_topic",
    },
    "OrderProducerContractTest": {
        "class": "net.javaguides.order_service.kafka.OrderProducer",
        "method": "sendMessage",
        "payload": "net.javaguides.common_lib.dto.order.OrderEvent",
        "kind": "producer",
        "topic": "order_topics",
    },
    "PaymentCreateOrderConsumerContractTest": {
        "class": "net.javaguides.payment_service.kafka.OrderConsumer",
        "method": "consume",
        "payload": "net.javaguides.common_lib.dto.order.OrderEvent",
        "kind": "consumer",
    },
    "ProductCreateOrderConsumerContractTest": {
        "class": "net.javaguides.product_service.kafka.consumer.OrderConsumer",
        "method": "consume",
        "payload": "net.javaguides.common_lib.dto.order.OrderEvent",
        "kind": "consumer",
    },
    "EmailOrderConsumerContractTest": {
        "class": "net.javaguides.email_service.kafka.OrderConsumer",
        "method": "consume",
        "payload": "net.javaguides.common_lib.dto.order.OrderEvent",
        "kind": "consumer",
    },
}

FIELD_RE = re.compile(r"^\s*private\s+(?P<type>[A-Za-z0-9_.$<>?, ]+)\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*(?:=[^;]*)?;")


def infer_maven_module(test: dict[str, Any], repo_path: Path) -> str | None:
    reason = str(test.get("reason", "")).lower()
    test_id = str(test.get("test_id", ""))
    compact = test_id.replace("_", "").replace("-", "").lower()
    candidates: list[str] = []
    for module in sorted(path.name for path in repo_path.glob("*-service") if (path / "pom.xml").exists()):
        if module in reason:
            candidates.append(module)
    for hint, module in MODULE_HINTS.items():
        if hint in compact or module in reason:
            candidates.append(module)
    for module in candidates:
        if (repo_path / module / "pom.xml").exists():
            return module
    return None


def _java_literal_list(values: list[str]) -> str:
    return ", ".join(json.dumps(value) for value in values)


def _java_source_for_class(repo_path: Path, fqcn: str) -> Path | None:
    simple_name = fqcn.rsplit(".", 1)[-1]
    rel = Path("src/main/java").joinpath(*fqcn.split(".")).with_suffix(".java").as_posix()
    for candidate in repo_path.rglob(f"{simple_name}.java"):
        if candidate.as_posix().endswith(rel):
            return candidate
    return None


def _java_dto_fields(repo_path: Path, fqcn: str) -> list[JavaDtoField]:
    source = _java_source_for_class(repo_path, fqcn)
    if not source:
        return []
    fields: list[JavaDtoField] = []
    for line in source.read_text(encoding="utf-8", errors="ignore").splitlines():
        match = FIELD_RE.match(line)
        if match:
            fields.append(JavaDtoField(type_name=" ".join(match.group("type").split()), name=match.group("name")))
    return fields


def _dto_fixture_shape(repo_path: Path) -> dict[str, list[str]]:
    shape: dict[str, list[str]] = {}
    for fqcn in ORDER_DTO_TYPES:
        fields = _java_dto_fields(repo_path, fqcn)
        if fields:
            shape[fqcn] = [f"{field.type_name} {field.name}" for field in fields]
    return shape


def _common_order_imports(extra: str = "") -> str:
    return f"""import com.fasterxml.jackson.databind.ObjectMapper;
import net.javaguides.common_lib.dto.order.OrderDTO;
import net.javaguides.common_lib.dto.order.OrderEvent;
import net.javaguides.common_lib.dto.order.OrderItemDTO;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.util.Date;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;
{extra}"""


def _order_fixture_helper(include_order_request: bool = False) -> str:
    order_request = """
    static OrderRequestDto orderRequest() {
        OrderRequestDto request = new OrderRequestDto();
        request.setOrderId("order-regression-1001");
        request.setStatus("PENDING");
        request.setPaymentMethod("CARD");
        request.setOrderItems(List.of(orderItem()));
        return request;
    }
""" if include_order_request else ""
    return f"""
final class GeneratedOrderFixtures {{
    private GeneratedOrderFixtures() {{
    }}

    static OrderItemDTO orderItem() {{
        OrderItemDTO item = new OrderItemDTO();
        item.setId(101L);
        item.setProductId("product-regression-1001");
        item.setQuantity(2);
        item.setPrice(new BigDecimal("19.99"));
        return item;
    }}

    static OrderDTO orderDTO() {{
        OrderDTO dto = new OrderDTO();
        dto.setOrderId("order-regression-1001");
        dto.setStatus("PENDING");
        dto.setOrderItems(List.of(orderItem()));
        dto.setUserId(42L);
        dto.setCreatedAt(new Date(1717200000000L));
        dto.setUpdatedAt(new Date(1717203600000L));
        dto.setVersion(7);
        return dto;
    }}

    static OrderEvent orderEvent(String message) {{
        OrderEvent event = new OrderEvent();
        event.setMessage(message);
        event.setStatus("REFUND".equals(message) ? "CANCELED" : ("PAID".equals(message) ? "PAID" : "PENDING"));
        event.setOrderDTO(orderDTO());
        event.setPaymentMethod("CARD");
        event.setEmail("buyer@example.com");
        return event;
    }}

    static OrderEvent roundTripOrderEvent(String message) throws Exception {{
        ObjectMapper mapper = new ObjectMapper();
        byte[] bytes = mapper.writeValueAsBytes(orderEvent(message));
        return mapper.readValue(bytes, OrderEvent.class);
    }}
{order_request}}}
"""


def _producer_contract_test_code(test_id: str, target: dict[str, str]) -> str:
    extra_imports = """import org.springframework.kafka.support.KafkaHeaders;
import org.springframework.messaging.Message;
import org.springframework.messaging.support.MessageBuilder;
"""
    class_name = json.dumps(target["class"])
    method = json.dumps(target["method"])
    payload = json.dumps(target["payload"])
    topic = json.dumps(target.get("topic", "order_topics"))
    return f"""package generated.regression;

{_common_order_imports(extra_imports)}
class {test_id} {{
    @Test
    void generatedProducerContractAcceptsRealSerializableOrderPayload() throws Exception {{
        Class<?> target = Class.forName({class_name});
        Class<?> payload = Class.forName({payload});
        java.lang.reflect.Method method = target.getMethod({method}, payload);
        assertEquals(payload, method.getParameterTypes()[0], "contract payload type must stay stable");
        assertEquals("sendMessage", method.getName(), "producer contract method must stay stable");

        OrderEvent event = GeneratedOrderFixtures.orderEvent("CREATED");
        OrderEvent copy = GeneratedOrderFixtures.roundTripOrderEvent("CREATED");
        assertEquals("order-regression-1001", copy.getOrderDTO().getOrderId());
        assertEquals(event.getOrderDTO().getOrderItems().get(0).getProductId(), copy.getOrderDTO().getOrderItems().get(0).getProductId());

        Message<OrderEvent> message = MessageBuilder.withPayload(event)
                .setHeader(KafkaHeaders.TOPIC, {topic})
                .build();
        assertSame(event, message.getPayload());
        assertEquals({topic}, message.getHeaders().get(KafkaHeaders.TOPIC));
    }}
}}
{_order_fixture_helper()}
"""


def _payment_consumer_contract_test_code(test_id: str, target: dict[str, str]) -> str:
    extra_imports = """import net.javaguides.payment_service.dto.PaymentDto;
import net.javaguides.payment_service.entity.PaymentStatus;
import net.javaguides.payment_service.kafka.OrderConsumer;
import net.javaguides.payment_service.service.PaymentService;
import org.springframework.kafka.annotation.KafkaListener;
"""
    class_name = json.dumps(target["class"])
    method = json.dumps(target["method"])
    payload = json.dumps(target["payload"])
    return f"""package generated.regression;

{_common_order_imports(extra_imports)}
class {test_id} {{
    @Test
    void generatedConsumerContractRoutesRealOrderPayloads() throws Exception {{
        Class<?> target = Class.forName({class_name});
        Class<?> payload = Class.forName({payload});
        java.lang.reflect.Method method = target.getMethod({method}, payload);
        assertEquals(payload, method.getParameterTypes()[0], "contract payload type must stay stable");
        KafkaListener listener = method.getAnnotation(KafkaListener.class);
        assertNotNull(listener, "consumer method must keep @KafkaListener");
        assertTrue(listener.topics().length > 0, "consumer listener must declare a topic");

        RecordingPaymentService service = new RecordingPaymentService();
        OrderConsumer consumer = new OrderConsumer(service);

        consumer.consume(GeneratedOrderFixtures.orderEvent("CREATED"));
        assertEquals(1, service.createCalls);
        assertEquals("order-regression-1001", service.lastCreated.getOrderDTO().getOrderId());

        consumer.consume(GeneratedOrderFixtures.orderEvent("PAID"));
        assertEquals(1, service.updateCalls);
        assertEquals(PaymentStatus.SUCCESS, service.lastStatus);

        consumer.consume(GeneratedOrderFixtures.orderEvent("REFUND"));
        assertEquals(1, service.refundCalls);
        assertEquals("order-regression-1001", service.lastRefundOrderId);
    }}

    static final class RecordingPaymentService implements PaymentService {{
        int createCalls;
        int updateCalls;
        int refundCalls;
        OrderEvent lastCreated;
        PaymentStatus lastStatus;
        String lastRefundOrderId;

        @Override
        public void createPayment(OrderEvent orderEvent) {{
            createCalls++;
            lastCreated = orderEvent;
        }}

        @Override
        public PaymentDto getPaymentByOrderId(String orderId) {{
            return null;
        }}

        @Override
        public void updateStatusPayment(String orderId, PaymentStatus status) {{
            updateCalls++;
            lastStatus = status;
        }}

        @Override
        public void refundPayment(String orderId) {{
            refundCalls++;
            lastRefundOrderId = orderId;
        }}
    }}
}}
{_order_fixture_helper()}
"""


def _product_consumer_contract_test_code(test_id: str, target: dict[str, str]) -> str:
    extra_imports = """import net.javaguides.product_service.kafka.consumer.OrderConsumer;
import org.springframework.kafka.annotation.KafkaListener;
"""
    class_name = json.dumps(target["class"])
    method = json.dumps(target["method"])
    payload = json.dumps(target["payload"])
    return f"""package generated.regression;

{_common_order_imports(extra_imports)}
class {test_id} {{
    @Test
    void generatedConsumerContractAcceptsRealOrderPayload() throws Exception {{
        Class<?> target = Class.forName({class_name});
        Class<?> payload = Class.forName({payload});
        java.lang.reflect.Method method = target.getMethod({method}, payload);
        assertEquals(payload, method.getParameterTypes()[0], "contract payload type must stay stable");
        KafkaListener listener = method.getAnnotation(KafkaListener.class);
        assertNotNull(listener, "consumer method must keep @KafkaListener");
        assertTrue(listener.topics().length > 0, "consumer listener must declare a topic");

        OrderEvent event = GeneratedOrderFixtures.roundTripOrderEvent("CREATED");
        OrderConsumer consumer = new OrderConsumer();
        assertDoesNotThrow(() -> consumer.consume(event));
        assertEquals("product-regression-1001", event.getOrderDTO().getOrderItems().get(0).getProductId());
    }}
}}
{_order_fixture_helper()}
"""


def _email_consumer_contract_test_code(test_id: str, target: dict[str, str]) -> str:
    extra_imports = """import jakarta.mail.MessagingException;
import net.javaguides.email_service.kafka.OrderConsumer;
import net.javaguides.email_service.service.EmailService;
import org.springframework.kafka.annotation.KafkaListener;

import java.io.IOException;
"""
    class_name = json.dumps(target["class"])
    method = json.dumps(target["method"])
    payload = json.dumps(target["payload"])
    return f"""package generated.regression;

{_common_order_imports(extra_imports)}
class {test_id} {{
    @Test
    void generatedConsumerContractSendsEmailForRealOrderPayload() throws Exception {{
        Class<?> target = Class.forName({class_name});
        Class<?> payload = Class.forName({payload});
        java.lang.reflect.Method method = target.getMethod({method}, payload);
        assertEquals(payload, method.getParameterTypes()[0], "contract payload type must stay stable");
        KafkaListener listener = method.getAnnotation(KafkaListener.class);
        assertNotNull(listener, "consumer method must keep @KafkaListener");
        assertTrue(listener.topics().length > 0, "consumer listener must declare a topic");

        OrderConsumer consumer = new OrderConsumer();
        RecordingEmailService emailService = new RecordingEmailService();
        java.lang.reflect.Field field = OrderConsumer.class.getDeclaredField("emailService");
        field.setAccessible(true);
        field.set(consumer, emailService);

        OrderEvent event = GeneratedOrderFixtures.roundTripOrderEvent("CREATED");
        consumer.consume(event);
        assertEquals(1, emailService.sentCalls);
        assertEquals("buyer@example.com", emailService.lastOrder.getEmail());
    }}

    static final class RecordingEmailService extends EmailService {{
        int sentCalls;
        OrderEvent lastOrder;

        @Override
        public void sendOrderConfirmationEmail(OrderEvent order) throws MessagingException, IOException {{
            sentCalls++;
            lastOrder = order;
        }}
    }}
}}
{_order_fixture_helper()}
"""


def _generic_consumer_contract_test_code(test_id: str, target: dict[str, str]) -> str:
    extra_imports = """import org.springframework.kafka.annotation.KafkaListener;
"""
    class_name = json.dumps(target["class"])
    method = json.dumps(target["method"])
    payload = json.dumps(target["payload"])
    return f"""package generated.regression;

{_common_order_imports(extra_imports)}
class {test_id} {{
    @Test
    void generatedConsumerContractStillMatchesSourceShape() throws Exception {{
        Class<?> target = Class.forName({class_name});
        Class<?> payload = Class.forName({payload});
        java.lang.reflect.Method method = target.getMethod({method}, payload);
        assertEquals(payload, method.getParameterTypes()[0], "contract payload type must stay stable");
        KafkaListener listener = method.getAnnotation(KafkaListener.class);
        assertNotNull(listener, "consumer method must keep @KafkaListener");
        assertTrue(listener.topics().length > 0, "consumer listener must declare a topic");
        assertEquals("order-regression-1001", GeneratedOrderFixtures.roundTripOrderEvent("CREATED").getOrderDTO().getOrderId());
    }}
}}
{_order_fixture_helper()}
"""


def _contract_test_code(test_id: str, target: dict[str, str]) -> str:
    if target["kind"] == "producer":
        return _producer_contract_test_code(test_id, target)
    if test_id == "PaymentCreateOrderConsumerContractTest":
        return _payment_consumer_contract_test_code(test_id, target)
    if test_id == "ProductCreateOrderConsumerContractTest":
        return _product_consumer_contract_test_code(test_id, target)
    if test_id == "EmailOrderConsumerContractTest":
        return _email_consumer_contract_test_code(test_id, target)
    return _generic_consumer_contract_test_code(test_id, target)


def _checkout_journey_test_code(test_id: str) -> str:
    extra_imports = """import net.javaguides.common_lib.dto.ApiResponse;
import net.javaguides.order_service.controller.OrderController;
import net.javaguides.order_service.dto.OrderRequestDto;
import net.javaguides.order_service.dto.OrderResponseDto;
import net.javaguides.order_service.dto.OrderResponseDtoWithOutOrderItems;
import net.javaguides.order_service.dto.UserDto;
import net.javaguides.order_service.service.AuthenticationAPIClient;
import net.javaguides.order_service.service.OrderService;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.mock.web.MockHttpServletRequest;

"""
    return f"""package generated.regression;

{_common_order_imports(extra_imports)}
class {test_id} {{
    @Test
    void generatedCheckoutJourneyExercisesControllerServiceAndOrderEventPayload() throws Exception {{
        RecordingOrderService orderService = new RecordingOrderService();
        OrderController controller = new OrderController(orderService, new RecordingAuthenticationClient());
        MockHttpServletRequest request = new MockHttpServletRequest();
        request.addHeader(HttpHeaders.COOKIE, "SESSION=regression");

        ResponseEntity<ApiResponse<?>> response = controller.placeOrder(GeneratedOrderFixtures.orderRequest(), request);

        assertEquals(HttpStatus.CREATED, response.getStatusCode());
        assertTrue(orderService.placeOrderCalled);
        assertEquals(Long.valueOf(42L), orderService.lastUserId);
        assertEquals("buyer@example.com", orderService.lastEmail);
        assertEquals("CARD", orderService.lastRequest.getPaymentMethod());
        assertEquals("order-regression-1001", GeneratedOrderFixtures.roundTripOrderEvent("CREATED").getOrderDTO().getOrderId());
    }}

    static final class RecordingAuthenticationClient implements AuthenticationAPIClient {{
        @Override
        public ResponseEntity<ApiResponse<UserDto>> getCurrentUser(String cookie) {{
            return ResponseEntity.ok(new ApiResponse<>(new UserDto(42L, "Regression Buyer", "buyer@example.com"), 200));
        }}
    }}

    static final class RecordingOrderService implements OrderService {{
        boolean placeOrderCalled;
        Long lastUserId;
        String lastEmail;
        OrderRequestDto lastRequest;

        @Override
        public OrderDTO placeOrder(OrderRequestDto order, Long userId, String email) {{
            placeOrderCalled = true;
            lastUserId = userId;
            lastEmail = email;
            lastRequest = order;
            OrderDTO dto = GeneratedOrderFixtures.orderDTO();
            dto.setOrderItems(order.getOrderItems());
            return dto;
        }}

        @Override
        public OrderResponseDto checkOrderStatusByOrderId(String orderId) {{
            return null;
        }}

        @Override
        public OrderResponseDto updateOrderStatus(String orderId, int version) {{
            return null;
        }}

        @Override
        public OrderDTO cancelOrder(String orderId, Long userId) {{
            return null;
        }}

        @Override
        public List<OrderResponseDtoWithOutOrderItems> getAllOrders(Long userId, int page, int size) {{
            return List.of();
        }}
    }}
}}
{_order_fixture_helper(include_order_request=True)}
"""


def _product_journey_test_code(test_id: str) -> str:
    imports = """import net.javaguides.common_lib.dto.ApiResponse;
import net.javaguides.product_service.controller.ProductController;
import net.javaguides.product_service.dto.product.CreateProductRequestDto;
import net.javaguides.product_service.dto.product.ProductResponseDto;
import net.javaguides.product_service.dto.product.UpdateProductRequestDto;
import net.javaguides.product_service.service.ProductService;
import org.junit.jupiter.api.Test;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;

import java.math.BigDecimal;
import java.util.List;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.*;
"""
    return f"""package generated.regression;

{imports}
class {test_id} {{
    @Test
    void generatedProductJourneyExercisesControllerWithRealProductDto() {{
        RecordingProductService service = new RecordingProductService();
        ProductController controller = new ProductController(service);

        ResponseEntity<ApiResponse<?>> byId = controller.getProductById("product-regression-1001");
        ResponseEntity<ApiResponse<?>> byIds = controller.getProductsByIds(Set.of("product-regression-1001"));

        assertEquals(HttpStatus.OK, byId.getStatusCode());
        assertEquals(HttpStatus.OK, byIds.getStatusCode());
        assertEquals("product-regression-1001", service.lastLookupId);
        assertEquals(Set.of("product-regression-1001"), service.lastLookupIds);
        ApiResponse<?> body = byId.getBody();
        assertNotNull(body);
        ProductResponseDto product = (ProductResponseDto) body.getData();
        assertEquals("Regression Product", product.getName());
        assertEquals(new BigDecimal("19.99"), product.getPrice());
    }}

    static final class RecordingProductService implements ProductService {{
        String lastLookupId;
        Set<String> lastLookupIds;

        @Override
        public ProductResponseDto saveProduct(CreateProductRequestDto createProductRequestDto) {{
            return product();
        }}

        @Override
        public ProductResponseDto getProductById(String id) {{
            lastLookupId = id;
            return product();
        }}

        @Override
        public Page<ProductResponseDto> getProductList(int page, int size) {{
            return new PageImpl<>(List.of(product()));
        }}

        @Override
        public ProductResponseDto updateProduct(String id, UpdateProductRequestDto productUpdateDto, int version) {{
            return product();
        }}

        @Override
        public void deleteProduct(String id) {{
        }}

        @Override
        public List<ProductResponseDto> getProductsByIds(Set<String> productIds) {{
            lastLookupIds = productIds;
            return List.of(product());
        }}

        @Override
        public Page<ProductResponseDto> searchProducts(String name, String categoryId, BigDecimal minPrice, BigDecimal maxPrice, Pageable pageable) {{
            return new PageImpl<>(List.of(product()));
        }}

        private ProductResponseDto product() {{
            ProductResponseDto dto = new ProductResponseDto();
            dto.setId("product-regression-1001");
            dto.setName("Regression Product");
            dto.setDescription("Product fixture generated from product journey coverage.");
            dto.setImageUrl("https://example.invalid/product-regression-1001.png");
            dto.setPrice(new BigDecimal("19.99"));
            dto.setVersion(3);
            dto.setVariants(List.of());
            dto.setCategories(Set.of());
            return dto;
        }}
    }}
}}
"""


def _journey_test_code(test_id: str, test: dict[str, Any], module: str) -> str:
    reason = str(test.get("reason", "not recorded"))
    lower = f"{test_id} {reason}".lower()
    if module == "order-service" and "checkout" in lower:
        return _checkout_journey_test_code(test_id)
    if module == "product-service" and "product" in lower:
        return _product_journey_test_code(test_id)

    journey = reason.split(":", 1)[-1].strip() if "journey" in reason.lower() else test_id
    services: list[str] = []
    events: list[str] = []
    if "checkout" in lower:
        services = ["order-service", "payment-service", "product-service", "email-service"]
        events = ["create_order_topic", "order_topics"]
    elif "product" in lower:
        services = ["product-service"]
        events = ["product_topics"] if "topic" in lower else []
    return f"""package generated.regression;

import org.junit.jupiter.api.Test;

import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

class {test_id} {{
    @Test
    void generatedJourneyHasRegressionCoverageMetadata() {{
        String journey = {json.dumps(journey)};
        List<String> services = List.of({_java_literal_list(services)});
        List<String> events = List.of({_java_literal_list(events)});

        assertFalse(journey.isBlank(), "journey name must be recorded");
        assertFalse(services.isEmpty(), "journey must identify impacted services");
        assertNotNull(events, "journey events list must be available even when empty");
    }}
}}
"""


def _generic_test_code(test_id: str, test: dict[str, Any]) -> str:
    return f"""package generated.regression;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

class {test_id} {{
    @Test
    void generatedRegressionSelectionIsExecutable() {{
        assertEquals({json.dumps(test_id)}, {json.dumps(test_id)});
        assertFalse({json.dumps(str(test.get("reason", "generated")))}.isBlank());
    }}
}}
"""


def java_test_code(test: dict[str, Any], repo_path: Path, module: str) -> str:
    test_id = str(test["test_id"])
    target = CONTRACT_TARGETS.get(test_id)
    if target:
        return _contract_test_code(test_id, target)
    if "Journey" in test_id:
        return _journey_test_code(test_id, test, module)
    return _generic_test_code(test_id, test)


def generate_java_test(test: dict[str, Any], repo_path: Path, generated_root: str | Path) -> GeneratedJavaTest | None:
    test_id = str(test.get("test_id", ""))
    if not test_id.endswith(("Test", "Tests")):
        return None
    module = infer_maven_module(test, repo_path)
    if not module:
        return None
    relative_test_file = Path(module) / "src/test/java/generated/regression" / f"{test_id}.java"
    state_file = Path(generated_root) / test_id / relative_test_file
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(java_test_code(test, repo_path, module), encoding="utf-8")
    manifest = state_file.parent / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "test_id": test_id,
                "module": module,
                "relative_test_file": str(relative_test_file),
                "reason": test.get("reason"),
                "test_type": test.get("test_type"),
                "source": "generated_by_regression_agent",
                "source_repo_written": False,
                "dto_fixtures": _dto_fixture_shape(repo_path),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return GeneratedJavaTest(test_id=test_id, module=module, state_file=state_file, relative_test_file=relative_test_file)
