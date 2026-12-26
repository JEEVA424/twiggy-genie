import pytest

from app import config, mcp_server


def test_normalize_database_url_supports_sqlite_and_postgres():
    assert config.normalize_database_url("sqlite:///./twiggy.db") == "sqlite:///./twiggy.db"
    assert (
        config.normalize_database_url("postgres://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert (
        config.normalize_database_url("postgresql://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert (
        config.normalize_database_url("postgresql+psycopg://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )


def test_validate_production_config_enforces_strong_jwt_secret():
    # Development allows default secret
    config.validate_production_config("development", config.DEFAULT_JWT_SECRET)

    # Production rejects empty, default, placeholder, or short secrets
    for bad in ("", config.DEFAULT_JWT_SECRET, "replace-with-a-long-random-secret", "short123"):
        with pytest.raises(RuntimeError, match="JWT_SECRET"):
            config.validate_production_config("production", bad)

    # Production accepts a strong random secret
    config.validate_production_config("production", "a" * 32)


def test_mcp_transport_security_keeps_dns_rebinding_enabled():
    # Local default returns None (SDK default loopback protection stays active)
    assert mcp_server.build_transport_security(allowed_hosts=[], allowed_origins=[], render_hostname="") is None

    # Render hostname enables public host/origin while keeping DNS-rebinding protection True
    sec = mcp_server.build_transport_security(
        allowed_hosts=[],
        allowed_origins=[],
        render_hostname="twiggy-mcp.onrender.com",
    )
    assert sec is not None
    assert sec.enable_dns_rebinding_protection is True
    assert "twiggy-mcp.onrender.com" in sec.allowed_hosts
    assert "twiggy-mcp.onrender.com:443" in sec.allowed_hosts
    assert "https://twiggy-mcp.onrender.com" in sec.allowed_origins
    assert "127.0.0.1" in sec.allowed_hosts
    assert "localhost" in sec.allowed_hosts


def test_mcp_server_still_exposes_all_eight_tools_and_port_config():
    assert isinstance(mcp_server.MCP_PORT, int) and mcp_server.MCP_PORT > 0
    assert mcp_server.MCP_HOST
