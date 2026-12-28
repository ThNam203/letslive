package logger

import (
	"context"
	"testing"

	"go.opentelemetry.io/otel/trace"
	"go.uber.org/zap"
	"go.uber.org/zap/zapcore"
	"go.uber.org/zap/zaptest/observer"
)

const traceID = "4bf92f3577b34da6a3ce929d0e0e4736"

func capture(t *testing.T) *observer.ObservedLogs {
	t.Helper()
	core, logs := observer.New(zapcore.DebugLevel)
	before := Logger
	Logger = zap.New(core).Sugar()
	t.Cleanup(func() { Logger = before })
	return logs
}

func requestContext(t *testing.T) context.Context {
	t.Helper()
	id, err := trace.TraceIDFromHex(traceID)
	if err != nil {
		t.Fatal(err)
	}
	span := trace.NewSpanContext(trace.SpanContextConfig{TraceID: id, SpanID: trace.SpanID{1}})
	ctx := trace.ContextWithSpanContext(context.Background(), span)
	return context.WithValue(ctx, "requestId", "req-1")
}

func TestLinesOfARequestCarryItsIDs(t *testing.T) {
	calls := map[string]func(context.Context){
		"Debugw": func(ctx context.Context) { Debugw(ctx, "failed: disk", "part", "vod") },
		"Infow":  func(ctx context.Context) { Infow(ctx, "failed: disk", "part", "vod") },
		"Warnw":  func(ctx context.Context) { Warnw(ctx, "failed: disk", "part", "vod") },
		"Errorw": func(ctx context.Context) { Errorw(ctx, "failed: disk", "part", "vod") },
		"Debugf": func(ctx context.Context) { Debugf(ctx, "failed: %s", "disk") },
		"Infof":  func(ctx context.Context) { Infof(ctx, "failed: %s", "disk") },
		"Warnf":  func(ctx context.Context) { Warnf(ctx, "failed: %s", "disk") },
		"Errorf": func(ctx context.Context) { Errorf(ctx, "failed: %s", "disk") },
	}
	for name, call := range calls {
		t.Run(name, func(t *testing.T) {
			logs := capture(t)
			call(requestContext(t))

			line := logs.All()[0]
			fields := line.ContextMap()
			if line.Message != "failed: disk" {
				t.Errorf("message = %q", line.Message)
			}
			if fields["requestId"] != "req-1" || fields["traceId"] != traceID {
				t.Errorf("fields = %v", fields)
			}
			if name[len(name)-1] == 'w' && fields["part"] != "vod" {
				t.Errorf("own fields are gone: %v", fields)
			}
		})
	}
}

func TestLinesOutsideARequest(t *testing.T) {
	for name, ctx := range map[string]context.Context{"background": context.Background(), "nil": nil} {
		t.Run(name, func(t *testing.T) {
			logs := capture(t)
			Errorf(ctx, "failed: %s", "disk")

			if fields := logs.All()[0].ContextMap(); len(fields) != 0 {
				t.Errorf("fields = %v, want none", fields)
			}
		})
	}
}
