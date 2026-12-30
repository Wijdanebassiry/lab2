package com.msoa.shipping_service.service;

import com.msoa.shipping_service.client.OrderClient;
import com.msoa.shipping_service.entity.Shipment;
import com.msoa.shipping_service.entity.ShipmentStatus;
import com.msoa.shipping_service.messaging.ShipmentEventPublisher;
import com.msoa.shipping_service.repository.ShipmentRepository;
import com.msoa.shipping_service.security.AuthenticatedUser;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.function.Executable;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

// Indépendant des noms de claims JWT : l'identité est fournie directement
class ShipmentAuthorizationTest {

    private final ShipmentRepository repository = mock(ShipmentRepository.class);
    private final ShipmentService service = new ShipmentService(
            repository, mock(OrderClient.class), mock(ShipmentEventPublisher.class));

    private final AuthenticatedUser owner = new AuthenticatedUser("user-1", "CUSTOMER");
    private final AuthenticatedUser other = new AuthenticatedUser("user-2", "CUSTOMER");
    private final AuthenticatedUser admin = new AuthenticatedUser("user-9", "ADMIN");

    private Shipment stored(String userId) {
        Shipment shipment = new Shipment();
        shipment.setId(1L);
        shipment.setOrderId("order-1");
        shipment.setUserId(userId);
        shipment.setStatus(ShipmentStatus.PREPARING);
        when(repository.findByOrderId("order-1")).thenReturn(Optional.of(shipment));
        when(repository.save(shipment)).thenReturn(shipment);
        return shipment;
    }

    private void assertForbidden(Executable action) {
        ResponseStatusException error = assertThrows(ResponseStatusException.class, action);
        assertEquals(HttpStatus.FORBIDDEN.value(), error.getStatusCode().value());
    }

    @Test
    void ownerAndAdminCanReadTheShipment() {
        stored("user-1");
        assertDoesNotThrow(() -> service.getShipmentByOrderId("order-1", owner));
        assertDoesNotThrow(() -> service.getShipmentByOrderId("order-1", admin));
    }

    @Test
    void otherCustomerCannotReadOrCancel() {
        Shipment shipment = stored("user-1");
        assertForbidden(() -> service.getShipmentByOrderId("order-1", other));
        assertForbidden(() -> service.cancelShipmentByOrderId("order-1", other));
        assertEquals(ShipmentStatus.PREPARING, shipment.getStatus());
        verify(repository, never()).save(any());
    }

    @Test
    void shipmentWithoutOwnerIsAdminOnly() {
        stored(null);
        assertForbidden(() -> service.getShipmentByOrderId("order-1", owner));
        assertDoesNotThrow(() -> service.getShipmentByOrderId("order-1", admin));
    }

    @Test
    void onlyAdminCanListAndAdvance() {
        when(repository.findAll()).thenReturn(List.of());
        assertForbidden(() -> service.getAllShipments(owner));
        assertForbidden(() -> service.updateShipmentStatus(1L, null, "Bearer x", owner));
        assertDoesNotThrow(() -> service.getAllShipments(admin));
    }

    @Test
    void shippedOrInTransitShipmentCannotBeCancelled() {
        for (ShipmentStatus status : new ShipmentStatus[]{
                ShipmentStatus.SHIPPED, ShipmentStatus.IN_TRANSIT}) {
            Shipment shipment = stored("user-1");
            shipment.setStatus(status);

            ResponseStatusException error = assertThrows(ResponseStatusException.class,
                    () -> service.cancelShipmentByOrderId("order-1", owner));

            assertEquals(HttpStatus.CONFLICT.value(), error.getStatusCode().value());
            assertEquals(status, shipment.getStatus());
        }
        verify(repository, never()).save(any());
    }

    @Test
    void orderEventCancelsPreparingShipmentOnce() {
        Shipment shipment = stored("user-1");

        service.cancelShipmentFromOrderEvent("order-1", "user-1");
        service.cancelShipmentFromOrderEvent("order-1", "user-1");

        assertEquals(ShipmentStatus.CANCELLED, shipment.getStatus());
        verify(repository, times(1)).save(shipment);
    }

    @Test
    void orderEventDoesNotCancelShippedShipmentOrAnotherUsers() {
        Shipment shipment = stored("user-1");
        service.cancelShipmentFromOrderEvent("order-1", "user-2");
        shipment.setStatus(ShipmentStatus.SHIPPED);
        service.cancelShipmentFromOrderEvent("order-1", "user-1");

        assertEquals(ShipmentStatus.SHIPPED, shipment.getStatus());
        verify(repository, never()).save(any());
    }
}
