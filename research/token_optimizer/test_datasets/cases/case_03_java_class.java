package com.pinocchio.auth;

import java.util.List;
import java.util.Optional;

public class UserService implements AutoCloseable {
    private final String realm;

    public UserService(String realm) {
        if (realm == null || realm.isEmpty()) {
            throw new IllegalArgumentException("Realm cannot be null or empty");
        }
        this.realm = realm;
    }

    public Optional<User> findById(String id) {
        assert id != null : "ID cannot be null";
        return DatabaseClient.queryUser(this.realm, id);
    }

    @Override
    public void close() {
        // Resource cleanup
    }
}
