package com.msoa.shipping_service.messaging;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.msoa.shipping_service.entity.Shipment;
import com.msoa.shipping_service.entity.ShipmentStatus;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.kafka.core.KafkaTemplate;

import java.util.concurrent.CompletableFuture;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class ShipmentEventPublisherTest {

    @SuppressWarnings("unchecked")
    private final KafkaTemplate<String, String> kafkaTemplate = mock(KafkaTemplate.class);
    private final ObjectMapper objectMapper = new ObjectMapper();
    private final ShipmentEventPublisher publisher =
            new ShipmentEventPublisher(kafkaTemplate, objectMapper, "shipments.events");

    private Shipment shipment() {
        Shipment shipment = new Shipment();
        shipment.setId(1L);
        shipment.setOrderId("order-123");
        shipment.setTrackingNumber("TRK-12345678");
        shipment.setStatus(ShipmentStatus.CANCELLED);
        return shipment;
    }

    @Test
    void publishesContractEnvelope() throws Exception {
        when(kafkaTemplate.send(anyString(), anyString(), anyString()))
                .thenReturn(new CompletableFuture<>());

        publisher.shipmentStatusChanged(shipment(), ShipmentStatus.PREPARING);

        ArgumentCaptor<String> json = ArgumentCaptor.forClass(String.class);
        verify(kafkaTemplate).send(eq("shipments.events"), eq("order-123"), json.capture());
        JsonNode event = objectMapper.readTree(json.getValue());
        assertEquals("ShipmentStatusChanged", event.get("eventType").asText());
        assertEquals("shipping", event.get("source").asText());
        assertEquals(1, event.get("version").asInt());
        assertEquals("CANCELLED", event.get("data").get("status").asText());
        assertEquals("PREPARING", event.get("data").get("previousStatus").asText());
    }

    @Test
    void kafkaFailureDoesNotFailTheOperation() {
        when(kafkaTemplate.send(anyString(), anyString(), anyString()))
                .thenThrow(new RuntimeException("Kafka indisponible"));

        assertDoesNotThrow(() -> publisher.shipmentCreated(shipment()));
    }
}
