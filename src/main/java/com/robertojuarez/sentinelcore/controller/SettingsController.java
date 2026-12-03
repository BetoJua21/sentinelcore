package com.robertojuarez.sentinelcore.controller;

import com.robertojuarez.sentinelcore.model.AccessLog;
import com.robertojuarez.sentinelcore.service.AdminCredentials;
import com.robertojuarez.sentinelcore.service.PortalSettings;
import org.bson.Document;
import org.springframework.boot.SpringBootVersion;
import org.springframework.data.domain.Sort;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.query.Query;
import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.support.RedirectAttributes;

import java.time.ZoneId;

@Controller
@RequestMapping("/settings")
public class SettingsController {
    private final PortalSettings settings;
    private final AdminCredentials credentials;
    private final MongoTemplate mongo;

    public SettingsController(PortalSettings settings, AdminCredentials credentials, MongoTemplate mongo) {
        this.settings = settings;
        this.credentials = credentials;
        this.mongo = mongo;
    }

    @GetMapping
    public String page(Model model) {
        var general = settings.general();
        model.addAttribute("general", general);
        model.addAttribute("zones", ZoneId.getAvailableZoneIds().stream().sorted().toList());
        model.addAttribute("backend", "Java " + Runtime.version().feature() + " · Spring Boot " + SpringBootVersion.getVersion());
        model.addAttribute("version", getClass().getPackage().getImplementationVersion());
        try {
            mongo.executeCommand(new Document("ping", 1));
            model.addAttribute("mongoStatus", "Disponible");
            AccessLog latest = mongo.findOne(new Query().with(Sort.by(Sort.Direction.DESC, "timestamp")).limit(1),
                    AccessLog.class);
            if (latest != null) {
                model.addAttribute("latest", general.format(latest.getTimestamp()));
            }
        } catch (RuntimeException ex) {
            model.addAttribute("mongoStatus", "No disponible");
        }
        return "settings";
    }

    @PostMapping
    public String save(@RequestParam String facility, @RequestParam String organization,
                       @RequestParam String timezone, @RequestParam int capacity, RedirectAttributes flash) {
        try {
            settings.save(facility, organization, timezone, capacity);
            flash.addFlashAttribute("success", "Configuración guardada.");
        } catch (IllegalArgumentException ex) {
            flash.addFlashAttribute("error", ex.getMessage());
        }
        return "redirect:/settings";
    }

    @PostMapping("/password")
    @ResponseBody
    public org.springframework.http.ResponseEntity<String> password(@RequestParam String current,
            @RequestParam String password, @RequestParam String confirmation) {
        try {
            credentials.change(current, password, confirmation);
            return org.springframework.http.ResponseEntity.ok("Contraseña guardada. Usa la nueva contraseña al volver al portal.");
        } catch (IllegalArgumentException ex) {
            return org.springframework.http.ResponseEntity.badRequest().body(ex.getMessage());
        }
    }
}
