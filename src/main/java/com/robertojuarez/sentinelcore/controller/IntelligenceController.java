package com.robertojuarez.sentinelcore.controller;

import com.robertojuarez.sentinelcore.service.PortalSettings;
import com.robertojuarez.sentinelcore.service.PortalUpdates;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;

import java.net.http.HttpClient;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Controller
@RequestMapping("/intelligence")
public class IntelligenceController {
    private final PortalSettings settings;
    private final RestClient reader;
    private final RestClient trainer;
    private final PortalUpdates updates;

    public IntelligenceController(PortalSettings settings, PortalUpdates updates,
                                  @Value("${sentinel.ai.url:http://127.0.0.1:5001}") String url,
                                  @Value("${SENTINEL_AI_TOKEN:}") String token) {
        this.settings = settings;
        this.updates = updates;
        this.reader = client(url, token, Duration.ofSeconds(8));
        this.trainer = client(url, token, Duration.ofMinutes(3));
    }

    private static RestClient client(String url, String token, Duration timeout) {
        var factory = new JdkClientHttpRequestFactory(HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(2)).build());
        factory.setReadTimeout(timeout);
        return RestClient.builder().baseUrl(url).defaultHeader("X-Sentinel-AI-Token", token)
                .requestFactory(factory).build();
    }

    @GetMapping
    public String page(Model model) {
        model.addAttribute("general", settings.general());
        return "intelligence";
    }

    @GetMapping("/status")
    @ResponseBody
    public ResponseEntity<?> status() {
        try {
            Status response = reader.get().uri("/health").retrieve().body(Status.class);
            if (response != null && "ok".equals(response.status())) {
                return ResponseEntity.ok(response);
            }
        } catch (RestClientException ex) {
            return failure(ex);
        }
        return error(HttpStatus.BAD_GATEWAY, "El servicio de IA devolvió un estado inválido.");
    }

    @RequestMapping(path = "/models/{source}/{kind}", method = {RequestMethod.GET, RequestMethod.POST})
    @ResponseBody
    public ResponseEntity<?> model(@PathVariable String source, @PathVariable String kind,
                                   jakarta.servlet.http.HttpServletRequest request) {
        if (!List.of("real", "demo").contains(source) || !List.of("forecast", "anomalies").contains(kind)) {
            return error(HttpStatus.NOT_FOUND, "Origen o modelo inválido.");
        }
        String zone = settings.general().timezone();
        try {
            var spec = "POST".equals(request.getMethod())
                    ? trainer.post().uri("/models/{source}/{kind}", source, kind)
                        .body(Map.of("timezone", zone)).retrieve()
                    : reader.get().uri("/models/{source}/{kind}?timezone={zone}", source, kind, zone).retrieve();
            Result result = spec.body(Result.class);
            if (result == null || !zone.equals(result.timezone()) || result.trainedAt() == null
                    || result.records() < 1 || result.metrics() == null
                    || ("forecast".equals(kind) && (result.predictions() == null || result.predictions().size() != 7
                    || result.historical() == null || result.evaluation() == null
                    || !result.metrics().keySet().equals(Set.of("MAE", "R²"))))
                    || ("anomalies".equals(kind) && (result.points() == null || result.alerts() == null
                    || result.threshold() == null || !Integer.valueOf(3).equals(result.clusters())
                    || !result.metrics().keySet().equals(Set.of("Silhouette"))))) {
                return error(HttpStatus.BAD_GATEWAY, "El servicio de IA devolvió un resultado incompleto.");
            }
            if ("POST".equals(request.getMethod())) {
                updates.publish("model:" + source + ":" + kind);
            }
            return ResponseEntity.ok(result);
        } catch (RestClientException ex) {
            return failure(ex);
        }
    }

    private ResponseEntity<?> failure(RestClientException ex) {
        if (ex instanceof RestClientResponseException response) {
            var status = HttpStatus.resolve(response.getStatusCode().value());
            if (status == HttpStatus.NOT_FOUND || status == HttpStatus.CONFLICT
                    || status == HttpStatus.UNPROCESSABLE_CONTENT || status == HttpStatus.SERVICE_UNAVAILABLE) {
                try {
                    ErrorMessage body = response.getResponseBodyAs(ErrorMessage.class);
                    if (body != null && body.error() != null) {
                        return ResponseEntity.status(status).body(body);
                    }
                } catch (RestClientException | IllegalStateException ignored) {
                    return error(HttpStatus.BAD_GATEWAY, "El servicio de IA devolvió una respuesta inválida.");
                }
            }
        }
        return error(HttpStatus.SERVICE_UNAVAILABLE, "Servicio de IA sin respuesta válida. Verifica que Python esté en ejecución.");
    }

    private ResponseEntity<ErrorMessage> error(HttpStatus status, String message) {
        return ResponseEntity.status(status).body(new ErrorMessage(message));
    }

    public record Status(String status) {}
    public record ErrorMessage(String error) {}
    public record Day(String date, int count, Integer actual) {}
    public record Point(int attempts, int denied, int cluster, boolean anomaly, int count) {}
    public record Alert(String timestamp, String uid, String behavior, String explanation, double score, String risk) {}
    public record Result(String trainedAt, int records, String timezone, Map<String, Double> metrics,
                         Integer trainingDays, Integer evaluationDays, List<Day> predictions,
                         List<Day> historical, List<Day> evaluation, Integer trainingWindows,
                         Integer windows, Integer clusters, Double threshold, List<Alert> alerts, List<Point> points) {}
}
