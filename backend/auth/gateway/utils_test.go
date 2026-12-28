package gateway

import (
	"context"
	"net/http/httptest"
	"testing"
)

func TestSetRequestIDHeaderForwardsTheRequestID(t *testing.T) {
	// the key RequestIDMiddleware uses
	ctx := context.WithValue(context.Background(), "requestId", "req-1")
	req := httptest.NewRequest("GET", "/v1/user", nil)

	if err := SetRequestIDHeader(ctx, req); err != nil {
		t.Fatal(err)
	}
	if got := req.Header.Get("X-Request-ID"); got != "req-1" {
		t.Errorf("X-Request-ID = %q, want req-1", got)
	}
}
