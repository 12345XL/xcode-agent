from xcode_agent.llm.credentials import SystemCredentialStore


class FakeKeyring:
    def __init__(self):
        self.values = {}

    def get_password(self, service, username):
        return self.values.get((service, username))

    def set_password(self, service, username, value):
        self.values[(service, username)] = value

    def delete_password(self, service, username):
        del self.values[(service, username)]


def test_system_credential_store_round_trip_without_plaintext_file():
    backend = FakeKeyring()
    store = SystemCredentialStore(backend)

    assert store.get_api_key("DEEPSEEK_API_KEY") is None
    store.set_api_key("DEEPSEEK_API_KEY", "secret-value")
    assert store.get_api_key("DEEPSEEK_API_KEY") == "secret-value"
    assert store.delete_api_key("DEEPSEEK_API_KEY") is True
    assert store.get_api_key("DEEPSEEK_API_KEY") is None
