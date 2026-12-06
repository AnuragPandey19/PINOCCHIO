package com.example.service;

public class MathProcessor {
    public static int divide(int a, int b) {
        if (b == 0) {
            throw new IllegalArgumentException("Zero division");
        }
        return a / b;
    }
}
