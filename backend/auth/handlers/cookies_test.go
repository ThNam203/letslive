package handlers

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

// The login cookies must stay with letslive.work: with SameSite=None, any other
// website could send requests as the visitor.
func TestLoginCookiesAreNotSentFromOtherSites(t *testing.T) {
	h := &AuthHandler{}
	rec := httptest.NewRecorder()
	h.setAccessTokenCookie(rec, "access", 300)
	h.setRefreshTokenCookie(rec, "refresh", 604800)

	cookies := rec.Result().Cookies()
	if len(cookies) != 2 {
		t.Fatalf("got %d cookies, want 2", len(cookies))
	}
	for _, c := range cookies {
		if c.SameSite != http.SameSiteLaxMode {
			t.Errorf("%s: SameSite = %v, want Lax (%v)", c.Name, c.SameSite, http.SameSiteLaxMode)
		}
	}
}
