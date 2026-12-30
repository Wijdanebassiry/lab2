package com.msoa.shipping_service.messaging;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.msoa.shipping_service.service.ShipmentService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Component;

/** Saga : annule l'expédition quand Orders publie OrderCancelled (CONTRACTS.md). */
@Component
public class OrderEventsConsumer {

    private static final Logger log = LoggerFactory.getLogger(OrderEventsConsumer.class);

    private final ShipmentService shipmentService;
    private final ObjectMapper objectMapper;

    public OrderEventsConsumer(ShipmentService shipmentService, ObjectMapper objectMapper) {
        this.shipmentService = shipmentService;
        this.objectMapper = objectMapper;
    }

    @KafkaListener(
            topics = "${app.kafka.topic.orders:orders.events}",
            groupId = "shipping-saga"
    )
    public void onOrderEvent(String payload) {
        JsonNode event;
        try {
            event = objectMapper.readTree(payload);
        } catch (JsonProcessingException error) {
            log.warn("Événement illisible ignoré sur orders.events");
            return;
        }

        if (!"OrderCancelled".equals(event.path("eventType").asText())) {
            return;
        }

        String orderId = event.path("data").path("orderId").asText();
        String userId = event.path("data").path("userId").asText();

        if (!"orders".equals(event.path("source").asText())
                || event.path("version").asInt() != 1
                || orderId.isBlank()
                || userId.isBlank()) {
            log.warn("OrderCancelled non conforme au contrat, ignoré");
            return;
        }

        // Une erreur technique (base indisponible) remonte : Kafka rejouera le message
        shipmentService.cancelShipmentFromOrderEvent(orderId, userId);
    }
}
