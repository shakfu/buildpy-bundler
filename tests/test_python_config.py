"""Tests for version-specific PythonConfig classes"""

import shutil
import subprocess
import sys
from unittest.mock import patch

import pytest

from buildpy import BASE_CONFIG, Project, PythonBuilder, PythonConfig315, ValidationError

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
