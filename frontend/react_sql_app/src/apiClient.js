import axios from "axios";
import { BASE_URL } from "./config/config";

console.log("BASE_URL:", BASE_URL);
const apiClient = axios.create({
  baseURL: BASE_URL,
});

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem("accessToken");

  console.log("REQUEST INTERCEPTOR:", config.url, token);

  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }

  return config;
});

apiClient.interceptors.response.use(
  (response) => response,

  async (error) => {
    const originalRequest = error.config;

    // Only handle 401 once
    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;

      try {
        const refreshToken = localStorage.getItem("refreshToken");

        if (!refreshToken) {
          throw new Error("No refresh token");
        }

        const response = await axios.post(
          "http://api.lottotry.com/api/auth/refresh",
          {
            refreshToken: refreshToken,
          },
          /* "https://localhost:5006/api/auth/refresh",
          {
            refreshToken: refreshToken,
          },*/
        );

        /*  const newAccessToken = response.data.accessToken;

        // Save new token
        localStorage.setItem("accessToken", newAccessToken); */

        const newAccessToken = response.data.accessToken;

        console.log("Refresh HTTP status:", response.status);
        console.log("Refresh successful:", !!newAccessToken);

        if (!newAccessToken) {
          throw new Error("Refresh response did not contain accessToken");
        }

        // Decode expiration for debugging (do not print the token)
        const payload = JSON.parse(
          atob(
            newAccessToken
              .split(".")[1]
              .replace(/-/g, "+")
              .replace(/_/g, "/"),
          ),
        );

        console.log("New token expires:", new Date(payload.exp * 1000));
        console.log("Current time:", new Date());
        console.log(
          "New token already expired:",
          Date.now() >= payload.exp * 1000,
        );

        localStorage.setItem("accessToken", newAccessToken);

        // IMPORTANT:
        // Explicitly replace Authorization on the original request
        originalRequest.headers = originalRequest.headers || {};

        originalRequest.headers.Authorization = `Bearer ${newAccessToken}`;

        console.log("RETRY AUTH:", originalRequest.headers.Authorization);

        // Try original request again
        return apiClient(originalRequest);
      } catch (refreshError) {
        console.log(
          "Refresh token expired or invalid:",
          refreshError.response?.data,
        );

        // Refresh failed → user must login again
        localStorage.removeItem("accessToken");
        localStorage.removeItem("refreshToken");
        localStorage.removeItem("username");

        window.location.href = "/login";

        return Promise.reject(refreshError);
      }
    }

    return Promise.reject(error);
  },
);

export default apiClient;
