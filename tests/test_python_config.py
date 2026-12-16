"""Tests for version-specific PythonConfig classes"""

import shutil
import subprocess
import sys
from unittest.mock import patch

import pytest

import buildpy
from buildpy import BASE_CONFIG, DEFAULT_PY_VERSIONS, Project, PythonBuilder, PythonConfig315, ValidationError

VARIANTS = [
    "static_max",
    "static_mid",
    "static_tiny",
    "static_bootstrap",
    "shared_max",
    "shared_mid",
    "shared_vanilla",
    "framework_max",
    "framework_mid",
]


def section_of(config, name):
    """return the Setup.local section containing name"""
    for section in ["core", "static", "shared", "disabled"]:
        if name in config.cfg[section]:
            return section
    return None


def test_builder_selects_config_315():
    builder = PythonBuilder(version="3.15.1")
    assert isinstance(builder.get_config(), PythonConfig315)


@pytest.mark.parametrize("platform", ["Darwin", "Linux"])
@pytest.mark.parametrize("ver", DEFAULT_PY_VERSIONS)
@pytest.mark.parametrize("variant", [v for v in VARIANTS if v != "shared_vanilla"])
def test_only_max_variants_include_ssl(variant, ver, platform):
    """mid and smaller variants target embedding, so they omit pip's _ssl/_hashlib"""
    config = make_config(ver, variant, platform)
    expected = variant.endswith("_max")
    for name in ["_ssl", "_hashlib"]:
        assert (section_of(config, name) != "disabled") is expected, name


def make_config(ver, variant, platform, **flags):
    cls = getattr(buildpy, "PythonConfig" + ver.replace(".", ""))
    with patch("buildpy.PLATFORM", platform):
        config = cls(BASE_CONFIG, variant.split("_")[0], **flags)
        config.apply(variant)
    return config


FLAG_MODULES = [
    ({"with_hashlib": True}, {"_hashlib"}),
    ({"with_openssl": True}, {"_hashlib", "_ssl"}),
    ({"with_hashlib": True, "with_openssl": True}, {"_hashlib", "_ssl"}),
]


@pytest.mark.parametrize("flags, added", FLAG_MODULES)
@pytest.mark.parametrize("platform", ["Darwin", "Linux"])
@pytest.mark.parametrize("ver", DEFAULT_PY_VERSIONS)
@pytest.mark.parametrize("variant", VARIANTS)
def test_openssl_flags_add_modules(variant, ver, platform, flags, added):
    plain = make_config(ver, variant, platform)
    config = make_config(ver, variant, platform, **flags)
    for name in ["_hashlib", "_ssl"]:
        before = section_of(plain, name)
        if name in added and before == "disabled":
            # placed as the build type's _max variant places it
            expected = "static" if variant.startswith("static") else "shared"
        else:
            expected = before
        assert section_of(config, name) == expected, name


@pytest.mark.parametrize("flags, added", FLAG_MODULES)
@pytest.mark.parametrize("variant", ["static_mid", "static_tiny"])
def test_openssl_flags_static_linux_hide_openssl_symbols(variant, flags, added):
    config = make_config("3.14", variant, "Linux", **flags)
    for name in added:
        assert "-Wl,--exclude-libs,libcrypto.a" in " ".join(config.cfg["extensions"][name])


@pytest.mark.parametrize("flags, added", FLAG_MODULES)
def test_openssl_flags_reach_config_and_cache_key(flags, added):
    plain = PythonBuilder(config="shared_mid")
    builder = PythonBuilder(config="shared_mid", **flags)
    config = builder.get_config()
    assert all(getattr(config, k) == v for k, v in flags.items())
    assert builder._get_build_cache_key() != plain._get_build_cache_key()


def test_hashlib_and_openssl_cache_keys_differ():
    hashlib_only = PythonBuilder(config="shared_mid", with_hashlib=True)
    openssl = PythonBuilder(config="shared_mid", with_openssl=True)
    assert hashlib_only._get_build_cache_key() != openssl._get_build_cache_key()


@pytest.mark.parametrize("short, full", DEFAULT_PY_VERSIONS.items())
def test_builder_resolves_short_version(short, full):
    assert PythonBuilder(version=short).version == full


def test_builder_keeps_full_version():
    assert PythonBuilder(version="3.14.2").version == "3.14.2"


@pytest.mark.parametrize("variant", VARIANTS)
def test_315_math_integer_follows_math(variant):
    config = PythonConfig315(BASE_CONFIG, variant.split("_")[0])
    getattr(config, variant)()
    assert section_of(config, "_math_integer") == section_of(config, "math")


@pytest.mark.parametrize("variant", VARIANTS)
def test_315_write_setup_local(variant, tmp_path):
    config = PythonConfig315(BASE_CONFIG, variant.split("_")[0])
    out = tmp_path / "Setup.local"
    config.write(variant, out)
    text = out.read_text()
    assert "mathintegermodule.c" in text or "_math_integer\n" in text
    assert "_remote_debugging_module.c" not in text
    # expat >= 2.9 includes random_dev_urandom.h for this flag; CPython does not vendor it
    assert "XML_DEV_URANDOM" not in text


@pytest.mark.parametrize("has_xcs", [True, False])
def test_configure_adds_xcs_when_present(has_xcs, tmp_path):
    project = Project()
    project.src = tmp_path / "src"
    builder = PythonBuilder(version="3.14.9", project=project, config="shared_mid")
    expat = builder.src_dir / "Modules" / "expat"
    expat.mkdir(parents=True)
    if has_xcs:
        (expat / "xcs.c").touch()
    with patch.object(builder, "cmd"):
        builder.configure()
    text = (builder.src_dir / "Modules" / "Setup.local").read_text()
    assert ("expat/xcs.c" in text) == has_xcs


def test_configure_does_not_duplicate_xcs(tmp_path):
    project = Project()
    project.src = tmp_path / "src"
    builder = PythonBuilder(version="3.15.1", project=project, config="shared_mid")
    expat = builder.src_dir / "Modules" / "expat"
    expat.mkdir(parents=True)
    (expat / "xcs.c").touch()
    with patch.object(builder, "cmd"):
        builder.configure()
    text = (builder.src_dir / "Modules" / "Setup.local").read_text()
    assert text.count("expat/xcs.c") == 1


def test_configure_does_not_leak_options_between_builders(tmp_path):
    defaults = (PythonBuilder.config_options.copy(), PythonBuilder.remove_patterns.copy())
    project = Project()
    project.src = tmp_path / "src"
    shared = PythonBuilder(version="3.15.1", project=project, config="shared_mid")
    (shared.src_dir / "Modules").mkdir(parents=True)
    with patch.object(shared, "cmd"):
        shared.configure()
    assert "--enable-shared" in shared.config_options
    assert "ensurepip" in shared.remove_patterns

    static = PythonBuilder(version="3.15.1", project=project, config="static_mid")
    assert "--enable-shared" not in static.config_options
    assert "ensurepip" not in static.remove_patterns
    assert (PythonBuilder.config_options, PythonBuilder.remove_patterns) == defaults


@pytest.mark.skipif(sys.platform != "darwin", reason="framework builds are macOS-only")
@pytest.mark.parametrize("variant", ["framework_max", "framework_mid"])
@pytest.mark.parametrize("ver", ["3.11", "3.12", "3.13", "3.14", "3.15"])
def test_framework_static_modules_have_no_link_deps(ver, variant):
    # the framework dylib link omits $(MODLIBS), dropping static modules' link deps
    config = PythonBuilder(version=f"{ver}.0", config=variant).get_config()
    getattr(config, variant)()
    for name in config.cfg["static"]:
        assert not any(a.startswith("-l") for a in config.cfg["extensions"][name]), name
    # link deps arrive via MODULE_*_LDFLAGS, invisible in the Setup.local line
    assert not {"_blake2", "_md5", "readline"} & set(config.cfg["static"])


@pytest.mark.parametrize("config", ["framework_mid", "shared_mid"])
def test_install_diverts_framework_extras(config, tmp_path):
    project = Project()
    project.install = tmp_path / "install"
    builder = PythonBuilder(version="3.15.1", project=project, config=config)
    with patch.object(builder, "cmd") as cmd:
        builder.install()
    args = cmd.call_args.args[0]
    assert args[:2] == ["make", "install"]
    overrides = [a for a in args if a.startswith(("FRAMEWORKUNIXTOOLSPREFIX=", "PYTHONAPPSDIR="))]
    if config.startswith("framework"):
        assert len(overrides) == 2
        assert all(str(builder.src_dir) in a for a in overrides)
    else:
        assert overrides == []


def _fake_install(builder):
    """create the artifacts _is_build_cached() checks for"""
    for path in (builder.staticlib, builder.executable):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def test_build_cache_requires_matching_stamp(tmp_path):
    project = Project()
    project.build = tmp_path / "build"
    project.install = project.build / "install"
    tiny = PythonBuilder(version="3.15.1", project=project, config="static_tiny")
    _fake_install(tiny)
    assert not tiny._is_build_cached()  # artifacts without stamp

    tiny._write_cache_stamp()
    assert tiny._is_build_cached()

    # same prefix, different config or patch version
    for other in (
        PythonBuilder(version="3.15.1", project=project, config="static_bootstrap"),
        PythonBuilder(version="3.15.0", project=project, config="static_tiny"),
    ):
        assert other.prefix == tiny.prefix
        assert not other._is_build_cached()


def test_install_invalidates_stamp(tmp_path):
    project = Project()
    project.build = tmp_path / "build"
    project.install = project.build / "install"
    builder = PythonBuilder(version="3.15.1", project=project, config="static_tiny")
    _fake_install(builder)
    builder._write_cache_stamp()
    with patch.object(builder, "cmd", side_effect=RuntimeError("make failed")):
        with pytest.raises(RuntimeError):
            builder.install()
    _fake_install(builder)
    assert not builder._is_build_cached()


@pytest.mark.parametrize("variant", VARIANTS)
def test_315_elementtree_requires_pyexpat(variant):
    config = PythonConfig315(BASE_CONFIG, variant.split("_")[0])
    getattr(config, variant)()
    if section_of(config, "pyexpat") == "disabled":
        assert section_of(config, "_elementtree") == "disabled"


# Modules/Setup.bootstrap.in in 3.14 and 3.15
BOOTSTRAP_314 = {"_datetime", "_opcode", "_sysconfig", "_types", "_typing"}


@pytest.mark.parametrize("variant", VARIANTS)
def test_315_upstream_bootstrap_modules_stay_builtin(variant):
    # static_bootstrap moves core into the *static* section; both are built in
    config = PythonConfig315(BASE_CONFIG, variant.split("_")[0])
    getattr(config, variant)()
    assert BOOTSTRAP_314 <= set(config.cfg["core"]) | set(config.cfg["static"])


def test_decimal_uses_bundled_libmpdec():
    builder = PythonBuilder(version="3.15.1")
    assert "--without-system-libmpdec" in builder.config_options
    # explicit flags on the Setup.local line would suppress MODULE__DECIMAL_LDFLAGS
    assert BASE_CONFIG["extensions"]["_decimal"] == ["_decimal/_decimal.c"]


@pytest.mark.parametrize("variant", VARIANTS)
def test_315_zlib_builtin_for_zipped_stdlib(variant):
    config = PythonConfig315(BASE_CONFIG, variant.split("_")[0])
    getattr(config, variant)()
    assert section_of(config, "zlib") != "disabled"


OTOOL_L = """\
Load command 3
          cmd LC_ID_DYLIB
      cmdsize 56
         name /abs/build/libpython3.15.dylib (offset 24)
Load command 4
          cmd LC_LOAD_DYLIB
         name /opt/homebrew/Cellar/mpdecimal/4.0.1/lib/libmpdec.4.dylib (offset 24)
Load command 5
          cmd LC_LOAD_DYLIB
         name /usr/lib/libSystem.B.dylib (offset 24)
Load command 6
          cmd LC_LOAD_WEAK_DYLIB
         name @executable_path/../lib/libpython3.15.dylib (offset 24)
Load command 7
          cmd LC_LOAD_DYLIB
         name /Users/me/My Libs/libfoo.dylib (offset 24)
Load command 8
          cmd LC_RPATH
         path /abs/build/lib (offset 12)
Load command 9
          cmd LC_RPATH
         path @loader_path/../lib (offset 12)
"""


def test_non_relocatable_refs_parses_otool(tmp_path):
    builder = PythonBuilder(version="3.15.1")
    with patch("buildpy.subprocess.check_output", return_value=OTOOL_L):
        refs = builder._non_relocatable_refs(tmp_path / "x")
    assert refs == [
        "/opt/homebrew/Cellar/mpdecimal/4.0.1/lib/libmpdec.4.dylib",
        "/Users/me/My Libs/libfoo.dylib",
        "rpath /abs/build/lib",
    ]


def test_post_process_stops_non_relocatable_build(tmp_path):
    project = Project()
    project.build = tmp_path / "build"
    project.install = project.build / "install"
    builder = PythonBuilder(version="3.15.1", project=project, config="shared_mid")
    with (
        patch("buildpy.PLATFORM", "Darwin"),
        patch.object(builder, "make_relocatable"),
        patch.object(builder, "check_relocatable", return_value=False),
        patch.object(builder, "validate_build", return_value=True) as validate,
    ):
        with pytest.raises(ValidationError, match="not relocatable"):
            builder.post_process()
    validate.assert_not_called()
    assert not builder._cache_stamp.exists()


def test_post_process_allows_relocatable_build(tmp_path):
    builder = PythonBuilder(version="3.15.1", config="shared_mid")
    with (
        patch("buildpy.PLATFORM", "Darwin"),
        patch.object(builder, "make_relocatable"),
        patch.object(builder, "check_relocatable", return_value=True),
        # a failed smoke test still only warns
        patch.object(builder, "validate_build", return_value=False),
    ):
        builder.post_process()


@pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("cc") is None,
    reason="needs macOS and a C compiler",
)
def test_check_relocatable_on_real_binaries(tmp_path):
    project = Project()
    project.install = tmp_path / "install"
    builder = PythonBuilder(version="3.15.1", project=project, config="shared_mid")
    bindir = builder.prefix / "bin"
    bindir.mkdir(parents=True)
    src = tmp_path / "main.c"
    src.write_text("int main(void) { return 0; }\n")
    libsrc = tmp_path / "foo.c"
    libsrc.write_text("int foo(void) { return 1; }\n")

    # a dylib whose own id is absolute is fine: only references count
    lib = builder.prefix / "lib" / "libfoo.dylib"
    lib.parent.mkdir()
    subprocess.check_call(["cc", "-dynamiclib", str(libsrc), "-o", str(lib)])
    subprocess.check_call(["cc", str(src), "-o", str(bindir / "clean")])
    assert builder.check_relocatable()

    subprocess.check_call(["cc", str(src), str(lib), "-o", str(bindir / "abs_dep")])
    assert not builder.check_relocatable()
    (bindir / "abs_dep").unlink()

    subprocess.check_call(["cc", str(src), "-Wl,-rpath,/opt/nowhere", "-o", str(bindir / "abs_rpath")])
    assert builder._non_relocatable_refs(bindir / "abs_rpath") == ["rpath /opt/nowhere"]
    assert not builder.check_relocatable()


HACL_HASHES = ["_md5", "_sha1", "_sha2", "_sha3", "_blake2"]


@pytest.mark.parametrize("variant", ["static_mid", "shared_mid"])
@pytest.mark.parametrize("ver", ["3.14", "3.15"])
def test_hacl_modules_static_without_duplicate_objects(ver, variant, tmp_path):
    # MODULE__HMAC_LDFLAGS lists every HACL hash object; the other static hashes must not repeat them
    config = PythonBuilder(version=f"{ver}.0", config=variant).get_config()
    out = tmp_path / "Setup.local"
    config.write(variant, out)
    assert {"_hmac", *HACL_HASHES} <= set(config.cfg["static"])
    lines = out.read_text().splitlines()
    for name in HACL_HASHES:
        assert f"MODULE_{name.upper()}_LDFLAGS=" in lines
    assert not any(line.startswith("MODULE__HMAC_LDFLAGS") for line in lines)


@pytest.mark.parametrize("ver", ["3.14", "3.15"])
def test_hacl_defs_only_cover_static_hashes(ver):
    config = PythonBuilder(version=f"{ver}.0", config="shared_mid").get_config()
    config.shared_mid()
    config.move_static_to_shared("_sha3")
    defs = config.defs()
    assert "MODULE__SHA3_LDFLAGS=" not in defs
    assert "MODULE__SHA2_LDFLAGS=" in defs


@pytest.mark.parametrize("ver", ["3.14", "3.15"])
def test_hacl_defs_empty_when_hmac_not_static(ver):
    config = PythonBuilder(version=f"{ver}.0", config="shared_vanilla").get_config()
    config.shared_vanilla()
    assert config.defs() == []


@pytest.mark.parametrize("variant", ["framework_max", "framework_mid"])
@pytest.mark.parametrize("ver", ["3.14", "3.15"])
def test_framework_hacl_modules_shared(ver, variant):
    config = PythonBuilder(version=f"{ver}.0", config=variant).get_config()
    getattr(config, variant)()
    assert not {"_hmac", *HACL_HASHES} & set(config.cfg["static"])
    assert config.defs() == []


@pytest.mark.parametrize("ver", ["3.11", "3.12", "3.13", "3.14", "3.15"])
@pytest.mark.parametrize("variant", VARIANTS)
def test_variants_apply_on_every_platform(ver, variant, tmp_path):
    # _scproxy is enabled only on Darwin; variants must not assume it moved out of 'disabled'
    config = PythonBuilder(version=f"{ver}.0", config=variant).get_config()
    config.write(variant, tmp_path / "Setup.local")


@pytest.mark.parametrize(
    ("is_package", "strip", "expected"),
    [(True, None, True), (False, None, False), (True, False, False), (False, True, True)],
)
def test_strip_defaults_to_packaged(is_package, strip, expected):
    builder = PythonBuilder(version="3.15.1", is_package=is_package, strip=strip)
    assert builder.strip is expected


def test_strip_changes_cache_key():
    stripped = PythonBuilder(version="3.15.1", strip=True)
    unstripped = PythonBuilder(version="3.15.1", strip=False)
    assert stripped._get_build_cache_key() != unstripped._get_build_cache_key()


def test_strip_binaries_selects_files(tmp_path):
    builder = PythonBuilder(version="3.15.1", install_dir=tmp_path, strip=True)
    (tmp_path / "bin").mkdir()
    (tmp_path / "lib").mkdir()
    (tmp_path / "bin" / "python3.15").write_bytes(b"\x7fELF" + b"\0" * 12)
    (tmp_path / "bin" / "python3").symlink_to("python3.15")
    (tmp_path / "bin" / "pip3").write_text("#!/bin/sh\n")
    (tmp_path / "lib" / "libpython3.15.a").write_bytes(b"!<arch>\n")
    (tmp_path / "lib" / "libpython3.15.dylib").write_bytes(b"\xcf\xfa\xed\xfe" + b"\0" * 12)
    with patch.object(builder, "cmd") as cmd:
        builder.strip_binaries()
    calls = [c.args[0] for c in cmd.call_args_list]
    assert calls[0] == ["strip", "-S", str(tmp_path / "lib" / "libpython3.15.a")]
    assert sorted(calls[1][2:]) == sorted(
        [str(tmp_path / "bin" / "python3.15"), str(tmp_path / "lib" / "libpython3.15.dylib")]
    )


@pytest.mark.parametrize("ver", DEFAULT_PY_VERSIONS)
@pytest.mark.parametrize("platform", ["Darwin", "Linux"])
def test_configure_vars_only_where_configure_misdetects(ver, platform):
    """3.11/3.12 enable macOS 27 dup3/pipe2 unchecked; 3.11-3.13 link libb2 found by pkg-config"""
    config = make_config(ver, "shared_mid", platform)
    expected = set()
    if platform == "Darwin" and ver in ("3.11", "3.12"):
        expected |= {"ac_cv_func_dup3=no", "ac_cv_func_pipe2=no"}
    if platform == "Darwin" and ver in ("3.11", "3.12", "3.13"):
        expected.add("PKG_CONFIG_LIBDIR=/var/empty")
    assert set(config.configure_vars) == expected
