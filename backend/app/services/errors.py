class AppError(Exception):
    def __init__(self, status: int, message: str, issues: list | None = None):
        super().__init__(message)
        self.status, self.message, self.issues = status, message, issues or []
