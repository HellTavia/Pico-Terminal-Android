class SSLContext:
    def wrap_socket(self, sock, server_side=False, server_hostname=None):
        raise OSError(113)

    def load_verify_locations(self, cadata=None):
        pass

    def load_cert_chain(self, certfile, keyfile):
        pass

    @property
    def check_hostname(self):
        return True


def create_default_context():
    return SSLContext()
