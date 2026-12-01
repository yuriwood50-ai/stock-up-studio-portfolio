"""Public stub: credentials and browser profiles are unavailable."""
def unavailable(*args, **kwargs):
    raise RuntimeError("Public portfolio: account and browser access disabled")
save_account = get_account = delete_account = ensure_login = open_profile = test_login = unavailable
