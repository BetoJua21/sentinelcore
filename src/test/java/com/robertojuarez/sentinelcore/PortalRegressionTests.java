package com.robertojuarez.sentinelcore;

import com.robertojuarez.sentinelcore.controller.RfidRegistrationController;
import com.robertojuarez.sentinelcore.service.PortalSettings;
import org.junit.jupiter.api.Test;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.time.LocalDate;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

class PortalRegressionTests {

    @Test
    void mexicoCityUsesHistoricalZoneRulesAndLocalMidnight() {
        var general = new PortalSettings.General("Instalación", "Organización",
                PortalSettings.DEFAULT_ZONE.getId(), 400);
        assertEquals("01/12/2026 23:59:59", general.format(Instant.parse("2026-12-02T05:59:59Z")));
        assertEquals("02/12/2026 00:00:00", general.format(Instant.parse("2026-12-02T06:00:00Z")));
        assertEquals(Instant.parse("2022-07-01T05:00:00Z"),
                LocalDate.of(2022, 7, 1).atStartOfDay(general.zone()).toInstant());
    }

    @Test
    void firstRfidCaptureSurvivesLaterScansAndRegistrationStarts() {
        var controller = new RfidRegistrationController(org.mockito.Mockito.mock(com.robertojuarez.sentinelcore.service.PortalUpdates.class));
        String id = controller.startRegistration().get("sessionId");
        assertEquals(Map.of("status", "WAITING"), controller.getStatus(id).getBody());
        assertEquals(Map.of("status", "CAPTURED"), controller.receiveScan(" a10 ").getBody());
        assertEquals(Map.of("status", "CAPTURED"), controller.receiveScan("B20").getBody());
        assertEquals(409, assertThrows(ResponseStatusException.class, controller::startRegistration)
                .getStatusCode().value());
        assertEquals(Map.of("status", "CAPTURED", "uid", "A10"), controller.getStatus(id).getBody());
        assertEquals(404, controller.getStatus(id).getStatusCode().value());
        assertEquals(409, controller.receiveScan("C30").getStatusCode().value());
    }
}
