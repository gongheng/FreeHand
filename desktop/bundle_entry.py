"""Entry point for the self-contained CLI shipped in desktop resources."""
import os
import ssl
import sys

# Where Linux distributions keep their CA bundle: Debian/Ubuntu/Arch, Fedora/RHEL, openSUSE, RHEL 7, Alpine/Omarchy.
LINUX_CA_FILES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/ca-bundle.pem",
                  "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem", "/etc/ssl/cert.pem")


def system_ca_file():
    """The system CA file for the bundled OpenSSL when its built-in paths do not fit this machine, else None."""
    if "SSL_CERT_FILE" in os.environ or "SSL_CERT_DIR" in os.environ:
        return None
    if sys.platform == "darwin":
        # The bundled OpenSSL can point at the build machine's Homebrew CA path, even on Macs without Homebrew.
        candidates = ("/etc/ssl/cert.pem",)
    elif sys.platform.startswith("linux"):
        # The bundled OpenSSL looks under the build machine's /usr/lib/ssl, which many distributions do not have.
        # A missing path is reported as None, so a machine where the defaults work is left alone.
        defaults = ssl.get_default_verify_paths()
        if defaults.cafile or defaults.capath:
            return None
        candidates = LINUX_CA_FILES
    else:
        return None
    return next((path for path in candidates if os.path.isfile(path)), None)


def use_system_libraries():
    # Linux's loader already has the search path it needs for this process. Do not pass PyInstaller's
    # private readline (and other bundled libraries) to system programs such as Bash.
    bundle = getattr(sys, "_MEIPASS", None)
    if sys.platform != "linux" or not getattr(sys, "frozen", False) or not bundle:
        return
    paths = os.environ.get("LD_LIBRARY_PATH", "").split(":")
    if bundle in paths:
        remaining = [path for path in paths if path != bundle]
        if remaining:
            os.environ["LD_LIBRARY_PATH"] = ":".join(remaining)
        else:
            del os.environ["LD_LIBRARY_PATH"]


use_system_libraries()
if sys.argv[1:2] == ["__terminal__"]:
    from freehand.terminal_child import main
    main()
elif sys.argv[1:2] == ["__acp_mcp__"]:              # a session MCP worker of `freehand acp` (acp_mcp.Slot)
    from freehand.acp_mcp import main
    main()
else:
    ca_file = system_ca_file()
    if ca_file:
        os.environ["SSL_CERT_FILE"] = ca_file

    from freehand.cli import main
    raise SystemExit(main())
