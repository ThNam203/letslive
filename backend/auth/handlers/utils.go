package handlers

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	serviceresponse "sen1or/letslive/auth/response"
	"sen1or/letslive/auth/types"
	"sen1or/letslive/shared/pkg/jwtauth"

	"github.com/gofrs/uuid/v5"
)

func writeResponse(w http.ResponseWriter, ctx context.Context, res *serviceresponse.Response[any]) {
	requestId, ok := ctx.Value("requestId").(string)
	if ok && len(requestId) > 0 {
		res.RequestId = requestId
	}

	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.WriteHeader(res.StatusCode)
	json.NewEncoder(w).Encode(res)
}

func (h *AuthHandler) setAuthJWTsInCookie(ctx context.Context, userId string, w http.ResponseWriter) error {
	tokensInfo, err := h.jwtService.GenerateTokenPair(ctx, userId)
	if err != nil {
		return err
	}

	h.setAccessTokenCookie(w, tokensInfo.AccessToken, tokensInfo.AccessTokenMaxAge)
	h.setRefreshTokenCookie(w, tokensInfo.RefreshToken, tokensInfo.RefreshTokenMaxAge)

	return nil
}

func (h *AuthHandler) setRefreshTokenCookie(w http.ResponseWriter, refreshToken string, maxAge int) {
	http.SetCookie(w, &http.Cookie{
		Name:  "REFRESH_TOKEN",
		Value: refreshToken,

		Path:     "/",
		MaxAge:   maxAge,
		HttpOnly: true,
		Secure:   true,
		SameSite: http.SameSiteLaxMode, // the web app and the API share a site (letslive.work); others must not send it
	})
}

func (h *AuthHandler) setAccessTokenCookie(w http.ResponseWriter, accessToken string, maxAge int) {
	http.SetCookie(w, &http.Cookie{
		Name:  "ACCESS_TOKEN",
		Value: accessToken,

		Path:        "/",
		MaxAge:      maxAge,
		HttpOnly:    true,
		Secure:      true,
		SameSite:    http.SameSiteLaxMode,
		Partitioned: true,
	})

}

func (h *AuthHandler) getUserIDFromCookie(r *http.Request) (*uuid.UUID, error) {
	accessTokenCookie, err := r.Cookie("ACCESS_TOKEN")
	if err != nil || len(accessTokenCookie.Value) == 0 {
		return nil, errors.New("missing credentials")
	}

	myClaims := types.MyClaims{}
	if err := jwtauth.Verify(r.Context(), accessTokenCookie.Value, &myClaims); err != nil {
		return nil, errors.New("invalid credentials")
	}

	userUUID, err := uuid.FromString(myClaims.UserId)
	if err != nil {
		return nil, errors.New("user id not valid")
	}

	return &userUUID, nil
}
