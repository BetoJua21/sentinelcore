package com.robertojuarez.sentinelcore.service;

import org.bson.Document;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.stereotype.Service;

import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.Locale;

@Service
public class PortalSettings {
    public static final ZoneId DEFAULT_ZONE = ZoneId.of("America/Mexico_City");
    private static final DateTimeFormatter FORMAT =
            DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm:ss", Locale.forLanguageTag("es-MX"));
    private final MongoTemplate mongo;

    public PortalSettings(MongoTemplate mongo) {
        this.mongo = mongo;
    }

    public record General(String facility, String organization, String timezone, int capacity) {
        public ZoneId zone() {
            return ZoneId.of(timezone);
        }

        public String timezoneLabel() {
            return DEFAULT_ZONE.getId().equals(timezone) ? "CDMX" : timezone;
        }

        public String format(Instant timestamp) {
            return FORMAT.withZone(zone()).format(timestamp);
        }
    }

    public General general() {
        Document data = mongo.findById("general", Document.class, "portal_settings");
        if (data == null) {
            return new General("SentinelCore", "SentinelCore", DEFAULT_ZONE.getId(), 400);
        }
        return new General(data.getString("facility"), data.getString("organization"),
                data.getString("timezone"), data.getInteger("capacity"));
    }

    public void save(String facility, String organization, String timezone, int capacity) {
        if (facility.isBlank() || facility.strip().length() > 120 || organization.isBlank()
                || organization.strip().length() > 120 || capacity < 1 || capacity > 1_000_000
                || !ZoneId.getAvailableZoneIds().contains(timezone)) {
            throw new IllegalArgumentException("Revisa los nombres, la zona horaria y la capacidad.");
        }
        mongo.save(new Document("_id", "general").append("facility", facility.strip())
                .append("organization", organization.strip()).append("timezone", timezone)
                .append("capacity", capacity), "portal_settings");
    }
}
