package api

import (
	"net/http"
	"net/http/httptest"
	"sen1or/letslive/shared/pkg/logger"
	"testing"

	"go.uber.org/zap"
	"go.uber.org/zap/zapcore"
	"go.uber.org/zap/zaptest/observer"
)

func TestAccessLogHasTheRequestID(t *testing.T) {
	core, logs := observer.New(zapcore.DebugLevel)
	before := logger.Logger
	logger.Logger = zap.New(core).Sugar()
	t.Cleanup(func() { logger.Logger = before })

	server := NewAPIServer(nil, nil, nil, nil, nil, nil, nil, nil, nil, nil)
	r := httptest.NewRequest(http.MethodGet, "/no-such-page", nil)
	r.Header.Set("X-Request-ID", "req-1")
	server.getHandler().ServeHTTP(httptest.NewRecorder(), r)

	lines := logs.FilterMessage("failed api call").All()
	if len(lines) != 1 {
		t.Fatalf("got %d access log lines, want 1", len(lines))
	}
	if got := lines[0].ContextMap()["requestId"]; got != "req-1" {
		t.Errorf("requestId = %v, want req-1", got)
	}
}
