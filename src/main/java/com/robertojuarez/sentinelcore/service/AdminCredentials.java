package com.robertojuarez.sentinelcore.service;

import com.mongodb.client.model.Filters;
import com.mongodb.client.model.Updates;
import org.bson.Document;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.security.core.userdetails.User;
import org.springframework.security.core.userdetails.UserDetails;
import org.springframework.security.core.userdetails.UserDetailsService;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;

@Service
public class AdminCredentials implements UserDetailsService {
    private static final String COLLECTION = "portal_credentials";
    private static final String ADMIN = "admin";
    private final MongoTemplate mongo;
    private final PasswordEncoder encoder;
    private final String bootstrapHash;

    public AdminCredentials(MongoTemplate mongo, PasswordEncoder encoder,
                            @Value("${SENTINEL_ADMIN_PASSWORD:}") String bootstrap) {
        this.mongo = mongo;
        this.encoder = encoder;
        this.bootstrapHash = validLength(bootstrap) ? encoder.encode(bootstrap) : null;
    }

    @Override
    public UserDetails loadUserByUsername(String username) {
        if (!ADMIN.equals(username)) {
            throw new UsernameNotFoundException("Cuenta desconocida");
        }
        Document admin = mongo.findById(ADMIN, Document.class, COLLECTION);
        String hash = admin == null ? bootstrapHash : admin.getString("passwordHash");
        if (hash == null) {
            throw new UsernameNotFoundException("Cuenta sin inicializar");
        }
        return User.withUsername(ADMIN).password(hash).roles("ADMIN").build();
    }

    public void change(String current, String password, String confirmation) {
        if (!validLength(password) || !password.equals(confirmation)) {
            throw new IllegalArgumentException("La contraseña nueva debe coincidir y tener entre 10 y 72 bytes UTF-8.");
        }
        String hash = loadUserByUsername(ADMIN).getPassword();
        if (current.getBytes(StandardCharsets.UTF_8).length > 72 || !encoder.matches(current, hash)) {
            throw new IllegalArgumentException("La contraseña actual es incorrecta.");
        }
        String replacement = encoder.encode(password);
        var collection = mongo.getCollection(COLLECTION);
        if (collection.updateOne(Filters.and(Filters.eq("_id", ADMIN), Filters.eq("passwordHash", hash)),
                Updates.set("passwordHash", replacement)).getMatchedCount() != 0) {
            return;
        }
        if (hash.equals(bootstrapHash)) {
            try {
                collection.insertOne(new Document("_id", ADMIN).append("passwordHash", replacement));
                return;
            } catch (com.mongodb.MongoWriteException ex) {
                if (ex.getError().getCategory() != com.mongodb.ErrorCategory.DUPLICATE_KEY) {
                    throw ex;
                }
            }
        }
        throw new IllegalArgumentException("La contraseña cambió durante la operación. Vuelve a iniciar sesión.");
    }

    private static boolean validLength(String password) {
        int length = password.getBytes(StandardCharsets.UTF_8).length;
        return length >= 10 && length <= 72 && !password.isBlank();
    }
}
