
package com.msoa.shipping_service.service;

import com.msoa.shipping_service.client.OrderClient;
import com.msoa.shipping_service.dto.ShipmentRequest;
import com.msoa.shipping_service.dto.ShipmentResponse;
import com.msoa.shipping_service.dto.UpdateShipmentStatusRequest;
import com.msoa.shipping_service.entity.Shipment;
import com.msoa.shipping_service.entity.ShipmentStatus;
import com.msoa.shipping_service.messaging.ShipmentEventPublisher;
import com.msoa.shipping_service.messaging.ShipmentRequestedMessage;
import com.msoa.shipping_service.repository.ShipmentRepository;
import com.msoa.shipping_service.security.AuthenticatedUser;

import lombok.RequiredArgsConstructor;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class ShipmentService {

    private static final Logger log = LoggerFactory.getLogger(ShipmentService.class);

    private final ShipmentRepository shipmentRepository;
    private final OrderClient orderClient;
    private final ShipmentEventPublisher eventPublisher;

    // 1. Get all shipments
    public List<ShipmentResponse> getAllShipments(AuthenticatedUser user) {

        requireAdmin(user);

        return shipmentRepository.findAll()
                .stream()
                .map(this::toResponse)
                .toList();
    }

    // 2. Get shipment by order ID
    public ShipmentResponse getShipmentByOrderId(String orderId, AuthenticatedUser user) {

        Shipment shipment = shipmentRepository.findByOrderId(orderId)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.NOT_FOUND,
                        "Shipment not found for this order"
                ));

        requireAccess(user, shipment.getUserId());

        return toResponse(shipment);
    }

    // 3. Create shipment through REST
    public ShipmentResponse createShipment(
            ShipmentRequest request,
            String authorization,
            AuthenticatedUser user
    ) {

        // Idempotency: return existing shipment if it already exists
        var existingShipment = shipmentRepository.findByOrderId(
                request.getOrderId()
        );

        if (existingShipment.isPresent()) {
            requireAccess(user, existingShipment.get().getUserId());
            return toResponse(existingShipment.get());
        }

        // Verify order with Orders microservice using JWT
        String ownerId = orderClient.verifyOrderIsPaid(
                request.getOrderId(),
                authorization
        );
        requireAccess(user, ownerId);

        // Create and save shipment
        Shipment savedShipment = createAndSaveShipment(
                request.getOrderId(),
                ownerId,
                request.getAddress().getName(),
                request.getAddress().getAddress(),
                request.getAddress().getCity()
        );

        return toResponse(savedShipment);
    }

    // 4. Create shipment from RabbitMQ event
    @Transactional
    public ShipmentResponse createShipmentFromEvent(
            ShipmentRequestedMessage message
    ) {

        // Validate incoming message
        message.validate();

        // Idempotency: ignore duplicate order events
        var existingShipment = shipmentRepository.findByOrderId(
                message.getOrderId()
        );

        if (existingShipment.isPresent()) {
            return toResponse(existingShipment.get());
        }

        // Payments publishes this event only after successful payment
        Shipment savedShipment = createAndSaveShipment(
                message.getOrderId(),
                message.getUserId(),
                message.getCustomer().getName(),
                message.getCustomer().getAddress(),
                message.getCustomer().getCity()
        );

        return toResponse(savedShipment);
    }

    // 5. Common method to create and save a shipment
    private Shipment createAndSaveShipment(
            String orderId,
            String userId,
            String name,
            String address,
            String city
    ) {

        Shipment shipment = new Shipment();

        shipment.setOrderId(orderId);
        shipment.setUserId(userId);
        shipment.setName(name);
        shipment.setAddress(address);
        shipment.setCity(city);

        shipment.setTrackingNumber(
                "TRK-" + UUID.randomUUID().toString().substring(0, 8)
        );

        shipment.setStatus(ShipmentStatus.PREPARING);

        Shipment savedShipment = shipmentRepository.save(shipment);
        eventPublisher.shipmentCreated(savedShipment);

        return savedShipment;
    }

    // 6. Update shipment status
    public ShipmentResponse updateShipmentStatus(
            Long id,
            UpdateShipmentStatusRequest request,
            String authorization,
            AuthenticatedUser user
    ) {

        requireAdmin(user);

        Shipment shipment = shipmentRepository.findById(id)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.NOT_FOUND,
                        "Shipment not found"
                ));

        ShipmentStatus newStatus = request.getStatus();

        // Check valid status transition
        boolean validTransition =
                (shipment.getStatus() == ShipmentStatus.PREPARING
                        && newStatus == ShipmentStatus.SHIPPED)

                        || (shipment.getStatus() == ShipmentStatus.SHIPPED
                        && newStatus == ShipmentStatus.IN_TRANSIT)

                        || (shipment.getStatus() == ShipmentStatus.IN_TRANSIT
                        && newStatus == ShipmentStatus.DELIVERED);

        if (!validTransition) {
            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "Invalid shipment status transition"
            );
        }

        // Synchronize with Orders BEFORE changing local shipment status
        if (newStatus == ShipmentStatus.SHIPPED
                || newStatus == ShipmentStatus.DELIVERED) {

            orderClient.updateOrderStatus(
                    shipment.getOrderId(),
                    newStatus.name(),
                    authorization
            );
        }

        // Save only after successful synchronization
        ShipmentStatus previousStatus = shipment.getStatus();
        shipment.setStatus(newStatus);

        Shipment updatedShipment = shipmentRepository.save(shipment);
        eventPublisher.shipmentStatusChanged(updatedShipment, previousStatus);

        return toResponse(updatedShipment);
    }

    // Cancel shipment for Saga compensation
    @Transactional
    public ShipmentResponse cancelShipmentByOrderId(String orderId, AuthenticatedUser user) {

        Shipment shipment = shipmentRepository.findByOrderId(orderId)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.NOT_FOUND,
                        "Shipment not found for this order"
                ));

        requireAccess(user, shipment.getUserId());

        if (shipment.getStatus() == ShipmentStatus.CANCELLED) {
            return toResponse(shipment);
        }

        // SHIPPED, IN_TRANSIT et DELIVERED : le colis est déjà parti
        if (shipment.getStatus() != ShipmentStatus.PREPARING) {
            throw new ResponseStatusException(
                    HttpStatus.CONFLICT,
                    "Only a PREPARING shipment can be cancelled"
            );
        }

        ShipmentStatus previousStatus = shipment.getStatus();
        shipment.setStatus(ShipmentStatus.CANCELLED);

        Shipment cancelledShipment = shipmentRepository.save(shipment);
        eventPublisher.shipmentStatusChanged(cancelledShipment, previousStatus);

        return toResponse(cancelledShipment);
    }
    // Saga : événement interne, sans utilisateur HTTP
    @Transactional
    public void cancelShipmentFromOrderEvent(String orderId, String userId) {
        Shipment shipment = shipmentRepository.findByOrderId(orderId).orElse(null);

        if (shipment == null || shipment.getStatus() == ShipmentStatus.CANCELLED) {
            return;
        }

        if (shipment.getUserId() != null && !shipment.getUserId().equals(userId)) {
            log.warn("OrderCancelled ignoré : utilisateur différent pour {}", orderId);
            return;
        }

        if (shipment.getStatus() != ShipmentStatus.PREPARING) {
            log.warn("OrderCancelled ignoré : expédition {} déjà {}", orderId, shipment.getStatus());
            return;
        }

        shipment.setStatus(ShipmentStatus.CANCELLED);
        Shipment cancelled = shipmentRepository.save(shipment);
        eventPublisher.shipmentStatusChanged(cancelled, ShipmentStatus.PREPARING);
    }

    private void requireAdmin(AuthenticatedUser user) {
        if (!user.isAdmin()) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Admin role required");
        }
    }

    private void requireAccess(AuthenticatedUser user, String ownerId) {
        if (!user.canAccess(ownerId)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Access denied to this shipment");
        }
    }

    // 7. Convert Entity to Response DTO
    private ShipmentResponse toResponse(Shipment shipment) {

        return new ShipmentResponse(
                shipment.getId(),
                shipment.getOrderId(),
                shipment.getTrackingNumber(),
                shipment.getName(),
                shipment.getAddress(),
                shipment.getCity(),
                shipment.getStatus(),
                shipment.getCreatedAt(),
                shipment.getUpdatedAt()
        );
    }
}

