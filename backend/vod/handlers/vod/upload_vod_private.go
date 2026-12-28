package vod

import (
	"context"
	"errors"
	"net/http"
	"sen1or/letslive/shared/pkg/logger"
	"sen1or/letslive/shared/pkg/tracer"
	"sen1or/letslive/vod/handlers/utils"
	response "sen1or/letslive/vod/response"
	"time"
)

const maxUploadSize = 100 << 20 // 100MB

// multipart form envelope (boundaries, part headers, other fields) is counted
// against the request body, so allow a little more than the file limit itself
const maxRequestSize = maxUploadSize + (1 << 20)

// how long a reply has to be written once the upload's work is done
const responseWriteWindow = 30 * time.Second

// the server's WriteTimeout starts when the request headers arrive, so on an
// upload it runs out during the body transfer and the MinIO upload, and the
// reply is dropped (Envoy then answers 503) even though the VOD was created;
// give each reply its own window instead
func extendWriteDeadline(ctx context.Context, w http.ResponseWriter) {
	if err := http.NewResponseController(w).SetWriteDeadline(time.Now().Add(responseWriteWindow)); err != nil {
		logger.Warnf(ctx, "failed to extend the upload write deadline: %v", err)
	}
}

func (h *VODHandler) UploadVODPrivateHandler(w http.ResponseWriter, r *http.Request) {
	ctx, cancelCtx := context.WithCancel(r.Context())
	defer cancelCtx()

	userId, err := utils.GetUserIdFromCookie(r)
	if err != nil {
		h.WriteResponse(w, ctx, err)
		return
	}

	r.Body = http.MaxBytesReader(w, r.Body, maxRequestSize)

	parseErr := r.ParseMultipartForm(32 << 20) // 32MB memory buffer
	extendWriteDeadline(ctx, w)
	if parseErr != nil {
		var maxBytesErr *http.MaxBytesError
		if errors.As(parseErr, &maxBytesErr) {
			h.WriteResponse(w, ctx, response.NewResponseFromTemplate[any](response.RES_ERR_VIDEO_TOO_LARGE, nil, nil, nil))
			return
		}
		h.WriteResponse(w, ctx, response.NewResponseFromTemplate[any](response.RES_ERR_INVALID_PAYLOAD, nil, nil, nil))
		return
	}

	file, header, fileErr := r.FormFile("file")
	if fileErr != nil {
		h.WriteResponse(w, ctx, response.NewResponseFromTemplate[any](response.RES_ERR_INVALID_PAYLOAD, nil, nil, nil))
		return
	}
	defer file.Close()

	if header.Size > maxUploadSize {
		h.WriteResponse(w, ctx, response.NewResponseFromTemplate[any](response.RES_ERR_VIDEO_TOO_LARGE, nil, nil, nil))
		return
	}

	title := r.FormValue("title")
	description := r.FormValue("description")
	visibility := r.FormValue("visibility")
	if visibility == "" {
		visibility = "public"
	}

	ctx, span := tracer.MyTracer.Start(ctx, "upload_vod_private_handler.vod_service.upload_vod")
	createdVOD, serviceErr := h.vodService.UploadVOD(ctx, *userId, title, description, visibility, header.Filename, header.Size, file)
	span.End()

	extendWriteDeadline(ctx, w)

	if serviceErr != nil {
		h.WriteResponse(w, ctx, response.FromError(serviceErr))
		return
	}

	h.WriteResponse(w, ctx, response.NewResponseFromTemplate(response.RES_SUCC_OK, createdVOD, nil, nil))
}
