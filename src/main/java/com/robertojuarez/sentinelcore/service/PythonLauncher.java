package com.robertojuarez.sentinelcore.service;

import jakarta.annotation.PreDestroy;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.TimeUnit;

@Component
@ConditionalOnProperty(name = "SENTINEL_START_PYTHON", havingValue = "true")
public class PythonLauncher implements ApplicationRunner {
    private static final Logger LOG = LoggerFactory.getLogger(PythonLauncher.class);

    private final int port;
    private Process flask;

    public PythonLauncher(@Value("${SENTINEL_AI_PORT:5001}") int port) {
        this.port = port;
    }

    @Override
    public void run(ApplicationArguments args) {
        if (portInUse()) {
            LOG.info("El puerto local {} está ocupado. Se conserva el servicio existente.", port);
            return;
        }

        Path project = Path.of("").toAbsolutePath();
        Path app = project.resolve("ml/app.py");
        Path windowsPython = project.resolve(".venv/Scripts/python.exe");
        Path python = Files.isRegularFile(windowsPython) ? windowsPython : project.resolve(".venv/bin/python");

        if (!Files.isRegularFile(app) || !Files.isRegularFile(python)) {
            LOG.warn("Flask no inició. Comprueba que el directorio de trabajo sea el proyecto y que exista .venv.");
            return;
        }

        try {
            ProcessBuilder launch = new ProcessBuilder(python.toString(), app.toString())
                    .directory(project.toFile())
                    .inheritIO();
            launch.environment().put("SENTINEL_JAVA_PARENT_PID", Long.toString(ProcessHandle.current().pid()));
            flask = launch.start();
            flask.onExit().thenAccept(process -> {
                if (process.exitValue() != 0) {
                    LOG.warn("Flask terminó con código {}.", process.exitValue());
                }
            });
        } catch (IOException ex) {
            LOG.warn("No se pudo iniciar Flask desde el entorno virtual.", ex);
        }
    }

    private boolean portInUse() {
        try (Socket socket = new Socket()) {
            socket.connect(new InetSocketAddress("127.0.0.1", port), 250);
            return true;
        } catch (IOException ex) {
            return false;
        }
    }

    @PreDestroy
    void stop() {
        if (flask == null || !flask.isAlive()) {
            return;
        }
        var descendants = flask.descendants().toList();
        descendants.reversed().forEach(ProcessHandle::destroy);
        flask.destroy();
        try {
            flask.waitFor(2, TimeUnit.SECONDS);
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
        } finally {
            descendants.stream().filter(ProcessHandle::isAlive).forEach(ProcessHandle::destroyForcibly);
            if (flask.isAlive()) {
                flask.destroyForcibly();
            }
        }
    }
}
