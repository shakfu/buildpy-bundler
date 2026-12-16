# Changelog

All notable changes to the buildpy project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Python 3.15 support via `PythonConfig315` (3.15.3). It adds `_math_integer`, which `math` imports at init, so the two always share a Setup.local section. It follows the upstream split of `_remote_debugging` into `Modules/_remote_debugging/`.
- On macOS, a build now stops with `ValidationError` if any Mach-O file under the install prefix references an absolute non-system dylib or `LC_RPATH`; each offender is logged. Validation previously ran only `python --version`, so a `_decimal` linked to Homebrew's `libmpdec.dylib` passed. The failed build is not stamped as cached, so a rerun rebuilds it.
- `-v` accepts a bare `major.minor` (e.g. `3.14`) and resolves it through `DEFAULT_PY_VERSIONS`. It previously requested `Python-3.14.tar.xz`, which python.org does not host.
- `--with-hashlib` adds `_hashlib` to variants that omit it (`_mid`, `_tiny`, `_bootstrap`); `--with-openssl` adds `_hashlib` and `_ssl`. Each module is placed as the build type's `_max` variant places it. Without `_hashlib`, `hashlib.pbkdf2_hmac` and `hashlib.scrypt` are missing, since 3.12 dropped their pure-Python fallbacks. Flags were chosen over new size tiers because key derivation and TLS are needed independently of module count. Both flags are part of the build cache key.
- Downloads are checked against pinned SHA-256 values from each publisher: python.org's release API, the OpenSSL and xz GitHub releases, and Homebrew's bzip2 formula. Cached archives are checked too; a mismatched cache is downloaded again, and a mismatched download fails with `DownloadError`. A Python version without a pinned value downloads with a warning.
- Packaged builds (`-m`, `*-pkg` types) are stripped by default; `--strip`/`--no-strip` overrides. Shared libraries and executables lose all unneeded symbols; static archives lose debug info only, so they still link. A stripped 3.15 `libpython` drops from 46.2 to 8.9 MiB. The setting is part of the build cache key. Measurements: `docs/dev/261216-report.md`.

### Changed

- Bundled OpenSSL is now 3.5.10 (was 1.1.1w, unsupported since September 2023). 3.5 is the only current LTS line, supported until 2030-04-08; 4.x was passed over because its lines end in 2027. It is configured `no-module`, so the legacy provider is built into `libcrypto` and nothing loads from the build machine's `MODULESDIR`. Static OpenSSL roughly doubles in size: `_hashlib` grows from 2.0 to 4.4 MB and `_ssl` from 2.6 to 5.3 MB on macOS arm64.
- Default Python version is now 3.14.11 (was 3.13.11). Default patch releases are now 3.11.18, 3.12.16, 3.13.18, 3.14.11 and 3.15.3. The `PythonConfig3xx.version` defaults now read `DEFAULT_PY_VERSIONS`; they had drifted from it (e.g. 3.12.10 vs 3.12.12).
- On 3.14+, `_sha1`, `_sha2`, `_sha3` and `_hmac` are static again, so `shared_mid` and `static_mid` leave `lib-dynload/` empty. They had been made shared because `MODULE__HMAC_LDFLAGS` repeats every HACL hash object (`_md5`, `_sha1`, `_sha2`, `_sha3`, `_blake2`); with all of them static, `libpython` links those objects twice and fails on duplicate symbols. When `_hmac` is static, Setup.local now empties `MODULE_*_LDFLAGS` for the other static HACL modules. This was chosen over linking the `LIBHACL_*_LIB_STATIC` archives because no rule builds those archives before `libpython`. Framework variants keep these modules shared, since the framework link omits `$(MODLIBS)`.

### Fixed

- OpenSSL, bzip2 and xz counted as built whenever their libraries existed under their unversioned `build/install/<name>` prefix, so a version bump kept linking the old release. A successful build now writes `.buildpy-version` to the prefix; it must match, and a rebuild clears the old prefix first. Existing installs have no stamp and rebuild once.
- On macOS with a macOS 27 SDK, 3.11 and 3.12 segfaulted in `os.pipe()` during `make`. The SDK declares `dup3` and `pipe2` as macOS 27.0+, configure enabled them, and on older macOS the weak-linked `pipe2` resolves to NULL. Configure now gets `ac_cv_func_dup3=no ac_cv_func_pipe2=no`, as 3.13 and 3.14 do themselves.
- On macOS, 3.11-3.13 builds failed relocatability validation when Homebrew's libb2 was installed: configure found it through pkg-config and linked `_blake2` to `libb2.1.dylib` by absolute path. Configure now gets `PKG_CONFIG_LIBDIR=/var/empty`, so pkg-config finds nothing, as on a stock Mac, and `_blake2` uses the vendored BLAKE2. This was chosen over editing `pyconfig.h`, since configure offers no `--without-libb2`.
- `ssl` looked for CA certificates under the build machine's `build/install/openssl/ssl`, which `install_sw` never creates, so default HTTPS verification failed. OpenSSL is now configured with `--openssldir=/etc/ssl`, the OS trust store on macOS and most Linux distributions. This was chosen over bundling certifi, which would go stale between builds. `SSL_CERT_FILE` still overrides it.
- `pyexpat` failed to compile on 3.14.9 and 3.15.x (`'random_dev_urandom.h' file not found`), then to link (`_xcslen` undefined). Their vendored expat 2.9.0 includes that header when `XML_DEV_URANDOM` is defined, and moves `xcslen()` into a new `expat/xcs.c`. The flag is dropped from `BASE_CONFIG` and `patch/shared.mid`, as in upstream `Setup.stdlib.in`; pyexpat seeds its hash salt from `_Py_HashSecret`. `xcs.c` is added whenever the source tree has it, because version configs cannot tell 3.14.2 from 3.14.9.
- `PythonBuilder.configure()` appended to the class-level `config_options` and `remove_patterns`, so a second builder in the same process inherited the first one's `--enable-shared`, `--without-ensurepip` and the like. Each instance now copies both lists.
- Framework builds failed to link `Python.framework/Versions/X.Y/Python` (undefined `rl_*`, `blake2b_*`, `Hacl_Hash_*`). CPython's framework dylib rule links `$(LIBS)` but not `$(MODLIBS)`, so static modules lose their link deps. `framework_max` now builds `readline`, `_blake2` and `_md5` shared.
- Framework `make install` replaced every `bin/` entry with a symlink to itself, and wrote `IDLE.app` and `Python Launcher.app` to `/Applications/Python X.Y/`. With `--prefix` inside the framework, configure points `FRAMEWORKUNIXTOOLSPREFIX` at that same `bin/`. `FRAMEWORKUNIXTOOLSPREFIX` and `PYTHONAPPSDIR` are now redirected into the source tree.
- A build counted as cached whenever `libpython` and the executable existed at the install prefix, whatever the config or patch version. Building `static_bootstrap` after `static_tiny`, or 3.15.1 after 3.15.0, silently kept the old install. A successful build now stamps its key (version, build type, config) under `build/.buildpy-cache/`; the stamp is removed when an install starts and must match.
- On 3.14+, `static_bootstrap` failed to link (`_PyDateTime_InitTypes` undefined) and `shared_vanilla` failed to compile `_typesmodule.c` (requires `Py_BUILD_CORE`). Upstream `Setup.bootstrap.in` builds `_datetime`, `_opcode`, `_sysconfig`, `_types` and `_typing` into the core since 3.14; `PythonConfig314` now lists them under `core`.
- `static_bootstrap` built but could not start ("can't decompress data; zlib not available"): it disabled `zlib`, which zipimport needs to read the deflated stdlib zip. `zlib` now stays built in.
- `static_tiny` disabled `pyexpat` but kept `_elementtree`, which imports it at init.
- `static_mid` built `_ssl` and `_hashlib`, and `static_tiny` built `_hashlib`. Only `_max` variants should: `_mid` and smaller target embedding and do not need pip. The Linux static-OpenSSL link flags move from `static_mid` to `static_max`. The build cache key omits config contents, so rebuild an existing `static_mid` or `static_tiny` with `-r`.
- `_decimal` linked Homebrew's `libmpdec.dylib` by absolute path, so builds were not relocatable, and static builds silently fell back to a shared `_decimal`. Since 3.13 configure prefers a system libmpdec, and the entry's explicit `-DCONFIG_64=1` suppressed `MODULE__DECIMAL_LDFLAGS`. Builds now pass `--without-system-libmpdec` and the entry carries no flags. The bundled copy is slated for removal in 3.16.
- On Linux, `static_tiny`, `framework_max` and `framework_mid` raised `ValueError: list.remove(x)`: they moved `_scproxy`, which is enabled only on macOS and otherwise stays in `disabled`.
- `--size-report` counted symlinked files at their targets' size, so `libpythonX.Y.so` and `bin/python3` were counted twice. On 3.15 `shared_mid` this inflated the total from 58.0 to 105.3 MiB.
- Dependency analysis listed the config's core modules as potentially unused. They are built in and cannot be removed.

## [0.1.2]

### Fixed

- Fixed `ValueError` in `PythonConfig313.patch()` where `ossaudiodev` and `spwd` were not in the disabled list on Linux (they were moved to static by the parent class)
- Added Linux platform support in `main()` - was previously raising `NotImplementedError`

### Added

- Added Linux dependencies documentation in README.md (`libsqlite3-dev`, `libpython3-dev`, `patchelf`)

## [0.1.1]

### Added

- **Dry-run mode** (`-n, --dry-run`): Preview build plan without building
  - Shows Python version, configuration, build/size type, platform
  - Displays configure options, dependencies, and module lists (core, static, shared, disabled)
  - Shows packages to be installed and installation directories
  - Useful for debugging configurations before committing to a build

- **Size report** (`-S, --size-report`): Analyze size breakdown of completed build
  - Shows component sizes: binaries, stdlib, lib-dynload, shared libraries, headers
  - Displays percentage breakdown and total size
  - Lists top 10 largest files
  - Useful for optimizing embedded deployments

- **Module dependency analyzer** (`-A, --analyze-deps`): Analyze stdlib dependencies of packages
  - Downloads packages specified via `-i/--install` and analyzes their Python files
  - Uses AST-based import detection to find stdlib module usage
  - Maps high-level imports to required C extension modules (e.g., `ssl` -> `_ssl`)
  - Compares against current config to identify disabled modules that need enabling
  - Identifies potentially unused modules that could be disabled for size optimization
  - Provides recommendations for config adjustments

- **Auto-configure feature** (`--auto-config`): Generate reduction manifest based on dependency analysis
  - Generates JSON manifest listing files to remove post-build (not Setup.local)
  - This approach preserves modules needed by ensurepip during build
  - Reductions are applied after build completes, before stdlib compression
  - `--auto-config-output PATH`: Custom output path for manifest (default: reduction-manifest.json)
  - Example: `buildpy -A -i ipython --auto-config`

- **Apply reductions** (`--apply-reductions`): Remove unused files from a completed build
  - Takes a reduction manifest JSON file and removes listed extensions/stdlib modules
  - `--reduction-copy DIR`: Apply reductions to a copy of the build (safer for testing)
  - `--skip-ziplib`: Build without compressing stdlib (required for reduction workflow)
  - `--ziplib`: Compress stdlib after applying reductions
  - Full workflow: `buildpy --skip-ziplib` -> `--apply-reductions` -> `--ziplib`
  - Non-destructive workflow: build normally, then slim down the result

- **Automatic size optimization** (`--auto-reduce`): Single-command workflow for size-optimized builds
  - Analyzes dependencies of packages specified via `-i/--install`
  - Caches the vanilla build at `build/install/python-shared-vanilla` for reuse
  - Copies cached build to `build/install/python-shared-reduced` for reduction
  - Applies reductions to remove unused extensions and stdlib modules
  - Compresses the reduced stdlib
  - Subsequent runs reuse the cached vanilla build (fast iterations)
  - Example: `buildpy -i ipython --auto-reduce`

- **Vanilla configuration** (`shared_vanilla`): New configuration for maximum flexibility
  - Builds most modules as shared extensions for post-build removal
  - Keeps core modules static that reference internal Python symbols (`_typing`, `_functools`, `_locale`, `_signal`, `_sre`, `_thread`, `posix`, `time`)
  - Enables optional modules like `_ctypes`, `_curses`, `_dbm`, `resource`, `syslog`, `termios`
  - Designed for post-build reduction workflows where unused extensions are removed
  - Used automatically by `--auto-reduce`

### Fixed

- **Config shallow copy bug**: Changed `Config.__init__` to use `copy.deepcopy()` instead of shallow `copy()`, preventing shared state between Config instances when creating multiple configurations

- **shared_vanilla build failure**: Fixed `_typing` module failing to build as shared library due to referencing internal Python symbol `__PyTypeAlias_Type`. Modules with `Py_BUILD_CORE_BUILTIN` flag or internal symbol dependencies now remain static

- **auto-reduce prefix bug**: Fixed `PythonBuilder.prefix` property to respect `_install_dir` when explicitly set, ensuring vanilla cache builds to correct location (`python-shared-vanilla` instead of `python-shared`)

- **auto-reduce analysis config mismatch**: Fixed analysis to use `shared_vanilla` config (matching the actual build), so modules like `_ssl` disabled in user's config are correctly identified as removable

- **zlib required for zipped stdlib**: Added `zlib` to `CORE_MODULES` since it's required to decompress the zipped stdlib at runtime

- **ensurepip missing in vanilla cache**: Fixed vanilla build to include ensurepip by using `_skip_pkg_install` flag instead of clearing `self.pkgs`, ensuring packages can be installed to reduced build

- **Package installation workflow**: Restructured auto-reduce to install packages before reductions (while all modules available), preserve them in temp during stdlib zipping, then restore to site-packages outside the zip (C extensions cannot be loaded from zips)

- **Transitive stdlib dependencies**: Added mappings for transitive dependencies in `STDLIB_TO_EXTENSION`:
  - `inspect` -> `_opcode` (via dis/opcode chain)
  - `dis` -> `_opcode`
  - `subprocess` -> `_posixsubprocess`, `select`, `fcntl`
  - `random` -> `_random`
  - `heapq` -> `_heapq`
  - `bisect` -> `_bisect`

## [0.1.1]

### Changed

- **Improved README.md**: Restructured documentation for better readability
  - Added Features, Requirements, and Quick Start sections
  - Reorganized CLI options into scannable table format
  - Added practical usage examples
  - Replaced verbose configuration descriptions with clear tables
  - Added Build Output section explaining directory structure
  - Fixed CLI usage examples (removed incorrect `build` argument)
  - Added missing CLI options (`-a`, `-b`, `-e`)

### Fixed

- **Package installation bug**: Fixed `install_pkgs()` using `self.required_packages` instead of `self.pkgs`, which caused user-specified packages via `-i/--install` to never be installed

- **Complete type annotations**: Fixed all 146 mypy type errors
  - Added return type annotations to all functions and methods
  - Fixed `Config.cfg` type from `dict[str, list[str]]` to `dict[str, Any]` for mixed value types
  - Added proper type annotations for `*args` and `**kwargs` parameters
  - Fixed `_validate_checksum` to use `hashlib.new()` instead of `getattr()`
  - Added explicit type annotations for class variables (`depends_on`, `lib_products`)
  - Fixed `main()` function variable typing to avoid inference issues
  - Added `log` attribute initialization to `Project` class

## [0.1.0]

- **Renamed to buildpy-bundler**: to avoid pypi name collision.

### Security

- **Fixed shell injection vulnerability**: Commands now use `shlex.split()` or list arguments instead of `shell=True`
- **Added checksum validation**: Downloads support optional SHA256/SHA512/MD5 verification to prevent tampered files
- **Fixed tarfile path traversal (CVE-2007-4559)**: Safe extraction backported for Python versions < 3.12
- **Added input validation**: URL validation for git clone operations prevents malicious URLs

### Added

- **Support for Python 3.14.0**
  - New `PythonConfig314` class with updated module configuration
  - Added modules: `_types`, `_hmac` (static by default)
  - Optional modules: `_remote_debugging`, `_zstd` (disabled by default)
  - Removed modules: `_contextvars` (now built-in), `_testexternalinspection` (deprecated)
  - Simplified hash module configurations (`_blake2`, `_md5`, `_sha1`, `_sha2`, `_sha3`)
- **Configurable installation directory**: New `install_dir` parameter generalizes deployment flexibility
  - **API**: `PythonBuilder(install_dir="/path/to/install")` - Direct specification of installation location
  - **CLI**: `--install-dir DIR` - Command-line option for custom installation directory
  - **Dynamic loader path computation**: `_compute_loader_path()` automatically derives `@loader_path` from relative position of `install_dir`
  - **Priority system**: `install_dir` > `is_package` > default (`build/install`) for backwards compatibility
  - **Framework builds**: Installed to `{install_dir}/Python.framework/Versions/{ver}/`
  - **Use cases**: Enables flexible deployment patterns (system-wide installs, containerized builds, embedded frameworks)
- **Exception hierarchy**: New custom exceptions (`BuildError`, `CommandError`, `DownloadError`, `ExtractionError`, `ValidationError`) replace `sys.exit()` calls
- **Platform detection utilities**: Centralized `PlatformInfo` class with properties (`is_darwin`, `is_linux`, `is_windows`, `is_unix`)
- **Build artifact validation**: `validate_build()` method performs smoke tests on built Python (version check, import tests, module validation)
- **Build caching strategy**: `_is_build_cached()` intelligently skips rebuilds when artifacts exist (CI/CD optimized)
- **Progress indicators**: User-friendly messages for download, extraction, configuration, and build phases
- **Type annotations**: Complete type hints added throughout codebase for better IDE support and type checking
- **Configurable install_name_id**: Added `install_name_id` field to `Config` class for customizing framework install names
  - Supports custom paths for specialized builds (e.g., Max/MSP integration)
  - Defaults to `@rpath/Python.framework/Versions/{ver}/Python` for framework builds
  - Can be overridden per-config for special deployment scenarios

### Changed

- **Refactored config class hierarchy**: Created intermediate `PythonConfig` class between `Config` and version-specific configs
  - New hierarchy: `Config` → `PythonConfig` → `PythonConfig311/312/313/314`
  - Moved common build variant methods (`static_max`, `framework_max`, etc.) to `PythonConfig` base class
  - Eliminated code duplication across Python version configs
  - Added `build_type` parameter to `PythonConfig.__init__()` for framework detection
- **Generalized install directory handling**: Replaced hardcoded `is_package` conditionals with flexible `install_dir` system
  - `PythonBuilder.__init__()` now accepts optional `install_dir` parameter
  - `prefix` property now uses `self._install_dir` instead of conditional logic
  - `configure()` method simplified to use `self._install_dir` directly
  - `post_process()` computes `@loader_path` dynamically via `_compute_loader_path()`
  - `WindowsPythonBuilder.prefix` now respects configurable `install_dir`
  - Backwards compatible: `is_package` parameter still supported
- **Refactored ziplib() logic**: Extracted duplicate code from `PythonBuilder` and `WindowsPythonBuilder` into base class with platform-specific hooks
  - `_get_lib_src_dir()` - Platform-specific library directory
  - `_precompile_lib()` - Bytecode compilation
  - `_handle_lib_dynload()` - Unix-specific lib-dynload handling
  - `_preserve_os_module()` / `_restore_os_module()` - Module preservation
  - `_cleanup_after_zip()` - Post-zip cleanup
  - `_get_zip_path()` - Platform-specific zip paths
- **Improved logging levels**: Reduced noise by converting verbose operations to DEBUG level
  - File operations (move, remove, makedirs) now DEBUG
  - Download/extraction operations now INFO (user-facing) or DEBUG (internal)
  - Build milestones remain INFO
  - Errors remain CRITICAL, warnings remain WARNING
- **Enhanced build caching**: Improved `can_run()` method with dependency checking and complete artifact validation
- **Generalized make_relocatable()**: Now uses configurable `install_name_id` from config instead of hardcoded Max/MSP path

### Removed

- **Dead code cleanup**: Removed commented-out code sections
  - Removed commented dependency iterator in `AbstractBuilder`
  - Removed obsolete platform checks in `PythonConfig312.patch()`
  - Removed commented Windows package installation code
  - Kept documented configuration options as valuable reference

### Fixed

- **Error handling**: All assertions replaced with proper exceptions
  - `Builder.setup()` now raises `ExtractionError` instead of `AssertionError`
  - `XzBuilder.setup()` now raises `BuildError` instead of `AssertionError`
  - `WindowsPythonBuilder.setup()` now raises `ExtractionError` instead of `AssertionError`
- **Exception chaining**: Proper exception chaining with `raise ... from e` for better debugging
- **Archive extraction**: Both tarfile and zipfile extraction now wrapped in proper exception handling

### Testing

- All 38 tests passing (100% pass rate)
- Updated test suite to match new exception types
- Fixed test expectations for command execution (list vs string arguments)
- **mypy type checking**: All type errors resolved, passes strict type checking
- Added comprehensive tests for `-i/--install` package installation feature
- Added tests for `pip_install` method in ShellCmd

### Type Safety

- Fixed `glob_move()` to properly convert Pathlike to Path before calling `.glob()`
- Fixed `downloaded_archive` property return type from `str` to `Path`
- Added type annotation for `WindowsPythonBuilder.lib_products: list[str]`
- All mypy errors resolved with zero issues found

## [0.0.2]

### Added
- Multi-language implementations (Python, Go, Rust, C++, Haskell, Swift)
- Support for static, shared, and framework builds
- Python 3.11, 3.12, and 3.13 configurations
- Custom module configuration via `Setup.local`
- Library zipping and bytecode precompilation
- Relocatable builds with @rpath handling (macOS)

### Features
- Single-file Python implementation (48KB)
- Cross-platform support (macOS, Linux, Windows)
- Dependency building (OpenSSL, bzip2, xz)
- Size optimization options
- Build type variants (max, mid, tiny, bootstrap)

---

## Notes

### Migration Guide

If you're upgrading from a previous version:

1. **Exception Handling**: Code that caught `SystemExit` should now catch specific exceptions:
   ```python
   # Old
   try:
       builder.cmd("some command")
   except SystemExit:
       handle_error()

   # New
   try:
       builder.cmd("some command")
   except CommandError:
       handle_error()
   ```

2. **Custom Installation Directories**: Use the new `install_dir` parameter for flexible deployments:
   ```python
   # API usage
   builder = PythonBuilder(version="3.14.0", config="framework_max",
                          install_dir="/opt/python")

   # CLI usage
   python3 buildpy.py -v 3.14.0 -c framework_max --install-dir /opt/python
   ```

3. **Python 3.14 Support**: Update version strings to use 3.14.x for latest Python features.

4. **Build Validation**: Builds now automatically validate after completion. Check logs for validation warnings.

5. **Logging**: Set `DEBUG=0` environment variable to reduce log verbosity in production.

6. **Caching**: Builds now intelligently skip when artifacts exist. Use `--reset` flag to force rebuild.

### Security Advisories

- **CVE-2007-4559**: Tarfile path traversal vulnerability has been mitigated for all Python versions
- Users should verify checksums when available by providing the `checksum` parameter to download operations

### Performance Improvements

- Build caching reduces CI/CD build times by skipping unnecessary rebuilds
- Parallel job support (`-j` flag) maintained and now shows job count in logs
- Download caching with checksum validation prevents re-downloading unchanged files
