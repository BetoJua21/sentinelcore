package com.robertojuarez.sentinelcore.service;

import jakarta.annotation.PreDestroy;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;
import org.springframework.web.socket.handler.ConcurrentWebSocketSessionDecorator;
import org.springframework.web.socket.handler.TextWebSocketHandler;

import java.io.IOException;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executors;

@Component
public class PortalUpdates extends TextWebSocketHandler {
    private final Map<String, WebSocketSession> sessions = new ConcurrentHashMap<>();
    private final java.util.concurrent.ExecutorService sender = Executors.newVirtualThreadPerTaskExecutor();

    @Override
    public void afterConnectionEstablished(WebSocketSession session) {
        sessions.put(session.getId(), new ConcurrentWebSocketSessionDecorator(session, 3000, 8192));
    }

    @Override
    public void afterConnectionClosed(WebSocketSession session, CloseStatus status) {
        sessions.remove(session.getId());
    }

    @Override
    public void handleTransportError(WebSocketSession session, Throwable error) {
        disconnect(session);
    }

    public void publish(String event) {
        TextMessage notification = new TextMessage(event);
        for (WebSocketSession session : sessions.values()) {
            if (!sender.isShutdown()) {
                try {
                    sender.execute(() -> deliver(session, notification));
                } catch (java.util.concurrent.RejectedExecutionException ignored) {
                    return;
                }
            }
        }
    }

    private void deliver(WebSocketSession session, TextMessage notification) {
        try {
            if (session.isOpen()) {
                session.sendMessage(notification);
            }
        } catch (IOException | IllegalStateException ex) {
            disconnect(session);
        }
    }

    private void disconnect(WebSocketSession session) {
        sessions.remove(session.getId());
        try {
            session.close(CloseStatus.SERVER_ERROR);
        } catch (IOException ignored) {
        }
    }

    @PreDestroy
    void shutdown() {
        sender.shutdownNow();
        sessions.values().forEach(this::disconnect);
    }
}
