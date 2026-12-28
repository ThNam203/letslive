package logger

import (
	"context"
	"os"
	"time"

	"go.opentelemetry.io/otel/trace"
	"go.uber.org/zap"
	"go.uber.org/zap/zapcore"
)

type LogLevel uint8

const (
	Debug LogLevel = iota
	Info
	Warn
	Error
)

var Logger *zap.SugaredLogger

func Init(level LogLevel) {
	// configure log option
	var l zapcore.Level
	config := zap.NewProductionEncoderConfig()
	config.EncodeTime = zapcore.TimeEncoderOfLayout(time.RFC3339)

	switch level {
	case Debug:
		l = zap.DebugLevel
	case Info:
		l = zap.InfoLevel
	case Warn:
		l = zap.WarnLevel
	case Error:
		l = zap.ErrorLevel
	default:
		if Logger == nil {
			l = zap.InfoLevel
		} else {
			return
		}
	}

	consoleWriter := zapcore.Lock(os.Stdout)

	core := zapcore.NewCore(
		zapcore.NewJSONEncoder(config),
		consoleWriter,
		l,
	)

	baseLogger := zap.New(core, zap.AddCaller(), zap.AddCallerSkip(1))

	Logger = baseLogger.Sugar()
	defer Logger.Sync()
}

// fromContext returns the logger with the IDs of the request that ctx belongs
// to. They are fields of the logger and not extra arguments, because the
// functions ending in f use their arguments to fill in the text.
func fromContext(ctx context.Context) *zap.SugaredLogger {
	if ctx == nil {
		return Logger
	}

	var fields []any
	if requestId, ok := ctx.Value("requestId").(string); ok && requestId != "" {
		fields = append(fields, "requestId", requestId)
	}
	if span := trace.SpanContextFromContext(ctx); span.HasTraceID() {
		fields = append(fields, "traceId", span.TraceID().String())
	}
	if len(fields) == 0 {
		return Logger
	}
	return Logger.With(fields...)
}

func Warnw(ctx context.Context, message string, keysAndValues ...any) {
	fromContext(ctx).Warnw(message, keysAndValues...)
}

func Warnf(ctx context.Context, message string, keysAndValues ...any) {
	fromContext(ctx).Warnf(message, keysAndValues...)
}

func Infow(ctx context.Context, message string, keysAndValues ...any) {
	fromContext(ctx).Infow(message, keysAndValues...)
}

func Panicw(ctx context.Context, message string, keysAndValues ...any) {
	fromContext(ctx).Panicw(message, keysAndValues...)
}

func Debugw(ctx context.Context, message string, keysAndValues ...any) {
	fromContext(ctx).Debugw(message, keysAndValues...)
}

func Errorw(ctx context.Context, message string, keysAndValues ...any) {
	fromContext(ctx).Errorw(message, keysAndValues...)
}

func Infof(ctx context.Context, template string, keysAndValues ...any) {
	fromContext(ctx).Infof(template, keysAndValues...)
}

func Panicf(ctx context.Context, template string, keysAndValues ...any) {
	fromContext(ctx).Panicf(template, keysAndValues...)
}

func Debugf(ctx context.Context, template string, keysAndValues ...any) {
	fromContext(ctx).Debugf(template, keysAndValues...)
}

func Errorf(ctx context.Context, template string, keysAndValues ...any) {
	fromContext(ctx).Errorf(template, keysAndValues...)
}
