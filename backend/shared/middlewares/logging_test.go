package middlewares

import (
	"net/http"
	"net/http/httptest"
	"sen1or/letslive/shared/pkg/logger"
	"testing"

	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/propagation"
	"go.uber.org/zap"
	"go.uber.org/zap/zapcore"
	"go.uber.org/zap/zaptest/observer"
)

func TestAccessLogCarriesTheIDsOnce(t *testing.T) {
	const traceID = "4bf92f3577b34da6a3ce929d0e0e4736"
	core, logs := observer.New(zapcore.DebugLevel)
	before, beforePropagator := logger.Logger, otel.GetTextMapPropagator()
	logger.Logger = zap.New(core).Sugar()
	otel.SetTextMapPropagator(propagation.TraceContext{})
	t.Cleanup(func() {
		logger.Logger = before
		otel.SetTextMapPropagator(beforePropagator)
	})

	handler := RequestIDMiddleware(LoggingMiddleware(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
	})))
	r := httptest.NewRequest(http.MethodGet, "/v1/vods/1", nil)
	r.Header.Set("X-Request-ID", "req-1")
	r.Header.Set("traceparent", "00-"+traceID+"-00f067aa0ba902b7-01")
	handler.ServeHTTP(httptest.NewRecorder(), r)

	lines := logs.FilterMessage("failed api call").All()
	if len(lines) != 1 {
		t.Fatalf("got %d access log lines, want 1", len(lines))
	}
	count := map[string]int{}
	for _, field := range lines[0].Context {
		count[field.Key]++
	}
	if count["requestId"] != 1 || count["traceId"] != 1 {
		t.Errorf("requestId %d times, traceId %d times, want once each", count["requestId"], count["traceId"])
	}
	fields := lines[0].ContextMap()
	if fields["requestId"] != "req-1" || fields["traceId"] != traceID {
		t.Errorf("fields = %v", fields)
	}
}
