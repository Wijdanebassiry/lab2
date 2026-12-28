package com.msoa.shipping_service.messaging;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.msoa.shipping_service.entity.Shipment;
import com.msoa.shipping_service.entity.ShipmentStatus;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

/** Publie les événements d'expédition selon l'enveloppe commune (CONTRACTS.md). */
@Component
public class ShipmentEventPublisher {

    private static final Logger log = LoggerFactory.getLogger(ShipmentEventPublisher.class);

    private final KafkaTemplate<String, String> kafkaTemplate;
    private final ObjectMapper objectMapper;
    private final String topic;

    public ShipmentEventPublisher(
            KafkaTemplate<String, String> kafkaTemplate,
            ObjectMapper objectMapper,
            @Value("${app.kafka.topic.shipments:shipments.events}") String topic
    ) {
        this.kafkaTemplate = kafkaTemplate;
        this.objectMapper = objectMapper;
        this.topic = topic;
    }

    public void shipmentCreated(Shipment shipment) {
        Map<String, Object> data = baseData(shipment);
        data.put("trackingNumber", shipment.getTrackingNumber());
        publishAfterCommit("ShipmentCreated", shipment.getOrderId(), data);
    }

    public void shipmentStatusChanged(Shipment shipment, ShipmentStatus previousStatus) {
        Map<String, Object> data = baseData(shipment);
        data.put("status", shipment.getStatus().name());
        data.put("previousStatus", previousStatus.name());
        publishAfterCommit("ShipmentStatusChanged", shipment.getOrderId(), data);
    }

    private Map<String, Object> baseData(Shipment shipment) {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("orderId", shipment.getOrderId());
        data.put("shipmentId", shipment.getId());
        return data;
    }

    // Publication seulement après l'enregistrement en base
    private void publishAfterCommit(String eventType, String orderId, Map<String, Object> data) {
        if (!TransactionSynchronizationManager.isSynchronizationActive()) {
            send(eventType, orderId, data);
            return;
        }
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override
            public void afterCommit() {
                send(eventType, orderId, data);
            }
        });
    }

    // Une panne de Kafka ne doit jamais faire échouer l'opération métier
    private void send(String eventType, String orderId, Map<String, Object> data) {
        try {
            Map<String, Object> event = new LinkedHashMap<>();
            event.put("eventId", UUID.randomUUID().toString());
            event.put("eventType", eventType);
            event.put("version", 1);
            event.put("occurredAt", Instant.now().toString());
            event.put("source", "shipping");
            event.put("data", data);

            String json = objectMapper.writeValueAsString(event);

            kafkaTemplate.send(topic, orderId, json).whenComplete((result, error) -> {
                if (error != null) {
                    log.error("Échec de publication {} pour la commande {}", eventType, orderId, error);
                } else {
                    log.info("Événement {} publié pour la commande {}", eventType, orderId);
                }
            });
        } catch (Exception error) {
            log.error("Échec de publication {} pour la commande {}", eventType, orderId, error);
        }
    }
}
