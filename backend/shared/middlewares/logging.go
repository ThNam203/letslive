package middlewares

import (
	"net"
	"net/http"
	"sen1or/letslive/shared/pkg/logger"
	"time"

	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/trace"
)

type loggingResponseWriter struct {
	w          http.ResponseWriter
	statusCode int
	bytes      int
}

func (lrw *loggingResponseWriter) Header() http.Header {
	return lrw.w.Header()
}

func (lrw *loggingResponseWriter) Write(data []byte) (int, error) {
	wb, err := lrw.w.Write(data)
	lrw.bytes += wb
	return wb, err
}

func (lrw *loggingResponseWriter) WriteHeader(statusCode int) {
	lrw.w.WriteHeader(statusCode)
	lrw.statusCode = statusCode
}

func LoggingMiddleware(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		timeStart := time.Now()
		lrw := &loggingResponseWriter{w: w}
		next.ServeHTTP(lrw, r)

		duration := time.Since(timeStart).Milliseconds()
		remoteAddr := r.Header.Get("X-Forwarded-For")
		if remoteAddr == "" {
			if ip, _, err := net.SplitHostPort(r.RemoteAddr); err != nil {
				remoteAddr = "unknown address"
			} else {
				remoteAddr = ip
			}
		}

		// The span starts further inside, so the trace is only known here from
		// the header the gateway sent.
		ctx := r.Context()
		if !trace.SpanContextFromContext(ctx).HasTraceID() {
			ctx = otel.GetTextMapPropagator().Extract(ctx, propagation.HeaderCarrier(r.Header))
		}

		fields := []any{
			"duration", duration,
			"method", r.Method,
			"remote#addr", remoteAddr,
			"response#bytes", lrw.bytes,
			"response#status", lrw.statusCode,
			"uri", r.RequestURI,
		}

		if lrw.statusCode/100 == 2 {
			if r.RequestURI != "/v1/health" {
				logger.Infow(ctx, "success api call", fields...)
			}
		} else if lrw.statusCode < 600 && lrw.statusCode >= 400 {
			logger.Errorw(ctx, "failed api call", fields...)
		} else {
			logger.Infow(ctx, "other api call", fields...)
		}
	})
}
