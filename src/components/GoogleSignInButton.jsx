import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { googleLogin as googleLoginApi } from "../services/api";
import { useAuth } from "../hooks/useAuth";

export function GoogleSignInButton({ onError, text = "Continue with Google" }) {
  const navigate = useNavigate();
  const { login } = useAuth();
  const containerRef = useRef(null);
  const buttonRef = useRef(null);
  const onErrorRef = useRef(onError);
  const loginRef = useRef(login);
  const [gsiReady, setGsiReady] = useState(false);
  const [loading, setLoading] = useState(false);
  const clientId = (import.meta.env.VITE_GOOGLE_CLIENT_ID || "").trim();

  onErrorRef.current = onError;
  loginRef.current = login;

  useEffect(() => {
    if (!clientId) return;

    let cancelled = false;
    const initGsi = () => {
      if (cancelled || !window.google?.accounts?.id || !buttonRef.current) return false;
      window.google.accounts.id.initialize({
        client_id: clientId,
        callback: async (response) => {
          if (!response?.credential) {
            onErrorRef.current?.("Google Sign-In did not return a credential.");
            return;
          }
          setLoading(true);
          onErrorRef.current?.("");
          try {
            const res = await googleLoginApi(response.credential);
            const { access_token, refresh_token, user } = res.data;
            loginRef.current({
              token: access_token,
              refresh_token,
              email: user?.email,
              name: user?.name,
              picture: user?.picture,
            });
            navigate("/dashboard");
          } catch (error) {
            onErrorRef.current?.(
              error.response?.data?.detail || "Google Sign-In failed. Please try again."
            );
          } finally {
            setLoading(false);
          }
        },
      });

      const parentWidth = containerRef.current?.offsetWidth || 360;
      const btnWidth = Math.min(400, Math.max(240, parentWidth));
      buttonRef.current.innerHTML = "";
      window.google.accounts.id.renderButton(buttonRef.current, {
        theme: "outline",
        size: "large",
        shape: "pill",
        width: btnWidth,
        text: "continue_with",
      });
      setGsiReady(true);
      return true;
    };

    if (!initGsi()) {
      const timer = setInterval(() => {
        if (initGsi()) clearInterval(timer);
      }, 250);
      const stopTimer = setTimeout(() => clearInterval(timer), 8000);
      return () => {
        cancelled = true;
        clearInterval(timer);
        clearTimeout(stopTimer);
      };
    }

    return () => {
      cancelled = true;
    };
  }, [clientId, navigate]);

  const handleFallbackClick = () => {
    if (!clientId) {
      onErrorRef.current?.(
        "Google Sign-In requires VITE_GOOGLE_CLIENT_ID in the root .env and GOOGLE_CLIENT_ID in backend/.env."
      );
      return;
    }
    if (window.google?.accounts?.id) {
      window.google.accounts.id.prompt();
    } else {
      onErrorRef.current?.("Google Sign-In script is still loading or blocked. Please refresh and try again.");
    }
  };

  return (
    <div ref={containerRef} className="w-full">
      {clientId && <div ref={buttonRef} className={`w-full flex justify-center ${gsiReady ? "" : "hidden"}`} />}
      {(!clientId || !gsiReady) && (
        <button
          type="button"
          onClick={handleFallbackClick}
          disabled={loading}
          className="w-full flex items-center justify-center gap-2 border border-[#D6E4FF] rounded-full px-4 py-3 bg-[#F0F5FF] text-[#1E293B] font-bold hover:bg-[#E6EEFF] transition-all shadow-sm disabled:opacity-50"
        >
          <img
            src="https://www.svgrepo.com/show/475656/google-color.svg"
            className="w-5 h-5"
            alt="Google"
          />
          {loading ? "Signing in with Google..." : text}
        </button>
      )}
    </div>
  );
}
