// inventory — ombor qoldiqlari xizmati (Go, faqat standart kutubxona).
// 11-mashg'ulot: nosozlik kiritish (chaos). 12-mashg'ulot: JSON jurnallar va korrelyatsiya ID.
package main

import (
	"encoding/json"
	"log"
	"log/slog"
	"math/rand"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"
)

var stock = map[string]int{"olma": 120, "non": 40, "sut": 25, "choy": 300, "shakar": 0}

// chaos: har bir so'rovga qo'shiladigan kechikish va xato ehtimoli
var (
	mu       sync.RWMutex
	delayMs  int
	failRate float64
)

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	json.NewEncoder(w).Encode(v)
}

// statusWriter javob kodini eslab qoladi (jurnal uchun)
type statusWriter struct {
	http.ResponseWriter
	code int
}

func (w *statusWriter) WriteHeader(c int) { w.code = c; w.ResponseWriter.WriteHeader(c) }

// withLogging har bir so'rov uchun bitta JSON jurnal yozuvi chiqaradi.
// correlation_id — X-Request-ID sarlavhasidan, trace_id — W3C traceparent sarlavhasidan olinadi.
func withLogging(logger *slog.Logger, next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		start := time.Now()
		sw := &statusWriter{ResponseWriter: w, code: 200}
		cid := r.Header.Get("X-Request-ID")
		if cid != "" {
			w.Header().Set("X-Request-ID", cid)
		}
		next.ServeHTTP(sw, r)
		traceID := ""
		if p := strings.Split(r.Header.Get("traceparent"), "-"); len(p) == 4 {
			traceID = p[1] // 00-<trace-id>-<span-id>-<flags>
		}
		if r.URL.Path == "/health" {
			return
		}
		level := slog.LevelInfo
		if sw.code >= 500 {
			level = slog.LevelError
		}
		logger.Log(r.Context(), level, "so'rov", "service", "inventory", "correlation_id", cid, "trace_id", traceID,
			"method", r.Method, "path", r.URL.Path, "status", sw.code,
			"duration_ms", float64(time.Since(start).Microseconds())/1000)
	})
}

func main() {
	host, _ := os.Hostname()
	logger := slog.New(slog.NewJSONHandler(os.Stdout, nil)).With("host", host)
	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}
	http.HandleFunc("/health", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, 200, map[string]string{"status": "ok", "host": host})
	})
	http.HandleFunc("/stock/", func(w http.ResponseWriter, r *http.Request) {
		mu.RLock()
		d, f := delayMs, failRate
		mu.RUnlock()
		if d > 0 {
			time.Sleep(time.Duration(d) * time.Millisecond)
		}
		if f > 0 && rand.Float64() < f {
			writeJSON(w, 500, map[string]string{"error": "ichki xato (chaos)", "host": host})
			return
		}
		item := strings.TrimPrefix(r.URL.Path, "/stock/")
		n, ok := stock[item]
		if !ok {
			writeJSON(w, 404, map[string]string{"error": "topilmadi", "item": item})
			return
		}
		writeJSON(w, 200, map[string]any{"item": item, "quantity": n, "host": host})
	})
	// POST /admin/chaos?delay_ms=3000&fail_rate=0.3   — nosozlik kiritish
	// POST /admin/chaos                               — normal holatga qaytarish
	http.HandleFunc("/admin/chaos", func(w http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodPost {
			d, _ := strconv.Atoi(r.URL.Query().Get("delay_ms"))
			f, _ := strconv.ParseFloat(r.URL.Query().Get("fail_rate"), 64)
			mu.Lock()
			delayMs, failRate = d, f
			mu.Unlock()
			logger.Warn("chaos yoqildi", "service", "inventory", "delay_ms", d, "fail_rate", f)
		}
		mu.RLock()
		defer mu.RUnlock()
		writeJSON(w, 200, map[string]any{"delay_ms": delayMs, "fail_rate": failRate, "host": host})
	})
	logger.Info("inventory ishga tushdi", "service", "inventory", "port", port)
	log.Fatal(http.ListenAndServe(":"+port, withLogging(logger, http.DefaultServeMux)))
}
