package com.robertojuarez.sentinelcore.config;

import com.robertojuarez.sentinelcore.service.PortalUpdates;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.socket.config.annotation.EnableWebSocket;
import org.springframework.web.socket.config.annotation.WebSocketConfigurer;
import org.springframework.web.socket.config.annotation.WebSocketHandlerRegistry;

@Configuration
@EnableWebSocket
public class PortalWebSocketConfig implements WebSocketConfigurer {
    private final PortalUpdates updates;

    public PortalWebSocketConfig(PortalUpdates updates) {
        this.updates = updates;
    }

    @Override
    public void registerWebSocketHandlers(WebSocketHandlerRegistry registry) {
        registry.addHandler(updates, "/ws/portal");
    }
}
