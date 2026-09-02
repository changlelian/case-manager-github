export const shouldHandleUnauthorizedResponse = error => (
  error.response?.status === 401 && !error.config?.skipAuthExpiredHandler
)
