
package com.msoa.shipping_service.service;

import com.msoa.shipping_service.client.OrderClient;
import com.msoa.shipping_service.dto.ShipmentRequest;
import com.msoa.shipping_service.dto.ShipmentResponse;
import com.msoa.shipping_service.dto.UpdateShipmentStatusRequest;
import com.msoa.shipping_service.entity.Shipment;
import com.msoa.shipping_service.entity.ShipmentStatus;
import com.msoa.shipping_service.repository.ShipmentRepository;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;

import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class ShipmentServiceTest {

    @Mock
    private ShipmentRepository shipmentRepository;

    @Mock
    private OrderClient orderClient;

    @InjectMocks
    private ShipmentService shipmentService;


    // Helper: create a shipment request
    private ShipmentRequest createRequest(String orderId) {

        ShipmentRequest request = new ShipmentRequest();
        request.setOrderId(orderId);

        ShipmentRequest.AddressRequest address =
                new ShipmentRequest.AddressRequest();

        address.setName("Demo Customer");
        address.setAddress("123 Main Street");
        address.setCity("Casablanca");

        request.setAddress(address);

        return request;
    }


    // Helper: create a shipment entity
    private Shipment createShipment(ShipmentStatus status) {

        Shipment shipment = new Shipment();

        shipment.setId(1L);
        shipment.setOrderId("order-123");
        shipment.setTrackingNumber("TRK-12345678");
        shipment.setName("Demo Customer");
        shipment.setAddress("123 Main Street");
        shipment.setCity("Casablanca");
        shipment.setStatus(status);

        return shipment;
    }


    // Helper: create a status update request
    private UpdateShipmentStatusRequest statusRequest(
            ShipmentStatus status) {

        UpdateShipmentStatusRequest request =
                new UpdateShipmentStatusRequest();

        request.setStatus(status);

        return request;
    }


    // TEST 1: Successful shipment creation
    @Test
    void createShipment_shouldSucceedWhenOrderIsPaid() {

        ShipmentRequest request = createRequest("order-123");

        when(shipmentRepository.findByOrderId("order-123"))
                .thenReturn(Optional.empty());

        when(shipmentRepository.save(any(Shipment.class)))
                .thenAnswer(invocation -> invocation.getArgument(0));

        ShipmentResponse response =
                shipmentService.createShipment(request);

        ArgumentCaptor<Shipment> captor =
                ArgumentCaptor.forClass(Shipment.class);

        verify(orderClient).verifyOrderIsPaid("order-123");
        verify(shipmentRepository).save(captor.capture());

        Shipment saved = captor.getValue();

        assertNotNull(response);
        assertEquals("order-123", saved.getOrderId());
        assertEquals("Demo Customer", saved.getName());
        assertEquals("Casablanca", saved.getCity());
        assertEquals(ShipmentStatus.PREPARING, saved.getStatus());
        assertTrue(saved.getTrackingNumber().startsWith("TRK-"));
    }


    // TEST 2: Duplicate shipment
    @Test
    void createShipment_shouldRejectDuplicateOrder() {

        ShipmentRequest request = createRequest("order-123");

        when(shipmentRepository.findByOrderId("order-123"))
                .thenReturn(Optional.of(createShipment(
                        ShipmentStatus.PREPARING)));

        ResponseStatusException exception =
                assertThrows(
                        ResponseStatusException.class,
                        () -> shipmentService.createShipment(request)
                );

        assertEquals(
                HttpStatus.CONFLICT,
                exception.getStatusCode()
        );

        verify(orderClient, never()).verifyOrderIsPaid(anyString());
        verify(shipmentRepository, never()).save(any(Shipment.class));
    }


    // TEST 3: Order is not paid
    @Test
    void createShipment_shouldRejectUnpaidOrder() {

        ShipmentRequest request = createRequest("order-123");

        when(shipmentRepository.findByOrderId("order-123"))
                .thenReturn(Optional.empty());

        doThrow(new ResponseStatusException(
                HttpStatus.BAD_REQUEST,
                "Order is not paid"
        )).when(orderClient).verifyOrderIsPaid("order-123");

        ResponseStatusException exception =
                assertThrows(
                        ResponseStatusException.class,
                        () -> shipmentService.createShipment(request)
                );

        assertEquals(
                HttpStatus.BAD_REQUEST,
                exception.getStatusCode()
        );

        verify(shipmentRepository, never()).save(any(Shipment.class));
    }


    // TEST 4: PREPARING -> SHIPPED
    @Test
    void updateStatus_shouldAllowPreparingToShipped() {

        Shipment shipment = createShipment(ShipmentStatus.PREPARING);

        when(shipmentRepository.findById(1L))
                .thenReturn(Optional.of(shipment));

        when(shipmentRepository.save(any(Shipment.class)))
                .thenAnswer(invocation -> invocation.getArgument(0));

        shipmentService.updateShipmentStatus(
                1L,
                statusRequest(ShipmentStatus.SHIPPED)
        );

        assertEquals(ShipmentStatus.SHIPPED, shipment.getStatus());
    }


    // TEST 5: SHIPPED -> IN_TRANSIT
    @Test
    void updateStatus_shouldAllowShippedToInTransit() {

        Shipment shipment = createShipment(ShipmentStatus.SHIPPED);

        when(shipmentRepository.findById(1L))
                .thenReturn(Optional.of(shipment));

        when(shipmentRepository.save(any(Shipment.class)))
                .thenAnswer(invocation -> invocation.getArgument(0));

        shipmentService.updateShipmentStatus(
                1L,
                statusRequest(ShipmentStatus.IN_TRANSIT)
        );

        assertEquals(ShipmentStatus.IN_TRANSIT, shipment.getStatus());
    }


    // TEST 6: IN_TRANSIT -> DELIVERED
    @Test
    void updateStatus_shouldAllowInTransitToDelivered() {

        Shipment shipment = createShipment(ShipmentStatus.IN_TRANSIT);

        when(shipmentRepository.findById(1L))
                .thenReturn(Optional.of(shipment));

        when(shipmentRepository.save(any(Shipment.class)))
                .thenAnswer(invocation -> invocation.getArgument(0));

        shipmentService.updateShipmentStatus(
                1L,
                statusRequest(ShipmentStatus.DELIVERED)
        );

        assertEquals(ShipmentStatus.DELIVERED, shipment.getStatus());
    }


    // TEST 7: Invalid status transition
    @Test
    void updateStatus_shouldRejectInvalidTransition() {

        Shipment shipment = createShipment(ShipmentStatus.PREPARING);

        when(shipmentRepository.findById(1L))
                .thenReturn(Optional.of(shipment));

        ResponseStatusException exception =
                assertThrows(
                        ResponseStatusException.class,
                        () -> shipmentService.updateShipmentStatus(
                                1L,
                                statusRequest(ShipmentStatus.DELIVERED)
                        )
                );

        assertEquals(
                HttpStatus.BAD_REQUEST,
                exception.getStatusCode()
        );

        verify(shipmentRepository, never()).save(any(Shipment.class));
    }


    // TEST 8: Shipment does not exist
    @Test
    void updateStatus_shouldReturnNotFoundWhenShipmentDoesNotExist() {

        when(shipmentRepository.findById(99L))
                .thenReturn(Optional.empty());

        ResponseStatusException exception =
                assertThrows(
                        ResponseStatusException.class,
                        () -> shipmentService.updateShipmentStatus(
                                99L,
                                statusRequest(ShipmentStatus.SHIPPED)
                        )
                );

        assertEquals(
                HttpStatus.NOT_FOUND,
                exception.getStatusCode()
        );
    }
}
