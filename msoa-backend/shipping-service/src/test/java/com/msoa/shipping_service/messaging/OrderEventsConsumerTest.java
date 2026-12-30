package com.msoa.shipping_service.messaging;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.msoa.shipping_service.service.ShipmentService;
import org.junit.jupiter.api.Test;

import static org.mockito.Mockito.*;

class OrderEventsConsumerTest {

    private final ShipmentService service = mock(ShipmentService.class);
    private final OrderEventsConsumer consumer =
            new OrderEventsConsumer(service, new ObjectMapper());

    private static String event(String type, String source) {
        return "{\"eventId\":\"e1\",\"eventType\":\"" + type + "\",\"version\":1,"
                + "\"occurredAt\":\"2026-12-30T10:00:00Z\",\"source\":\"" + source + "\","
                + "\"data\":{\"orderId\":\"order-1\",\"userId\":\"user-1\"}}";
    }

    @Test
    void orderCancelledCancelsTheShipment() {
        consumer.onOrderEvent(event("OrderCancelled", "orders"));

        verify(service).cancelShipmentFromOrderEvent("order-1", "user-1");
    }

    @Test
    void otherOrInvalidEventsAreIgnored() {
        consumer.onOrderEvent(event("OrderCreated", "orders"));
        consumer.onOrderEvent(event("OrderCancelled", "shipping"));
        consumer.onOrderEvent("not json");

        verifyNoInteractions(service);
    }
}
