# TODO

Future feature ideas for buildpy-bundler.

## Critical

## High

### Verification

- [ ] **Rebuild 3.11-3.13 after the 3.15 work**
  - Shared code changed: `--without-system-libmpdec`, `_decimal` entry flags, `zlib` kept in `static_bootstrap`, `readline`/`_blake2`/`_md5` shared in framework builds, `_elementtree` disabled in `static_tiny`, build-cache stamps, relocatability gate
  - 3.14.9 and 3.15.1: all 9 variants rebuilt and relocatable on macOS arm64
  - Unverified on 3.11-3.13: that the flag-free `_decimal` entry still gets configure's libmpdec flags via `MODULE__DECIMAL_*`; only unit tests cover these versions

- [ ] **Relocatability check on Linux**
  - `check_relocatable()` covers macOS only (`otool -l`)
  - Linux equivalent: absolute `RPATH`/`RUNPATH` (not `$ORIGIN`) and non-system `NEEDED` resolutions via `readelf -d`/`ldd`
  - Optionally move the install and re-run an import check on both platforms

- [ ] **Variant matrix target**
  - e.g. `make matrix VER=3.15.1`: build every variant, import each enabled module, check disabled ones are absent and static/shared linkage matches the config
  - Running this by hand found bugs that unit tests missed: framework link and install, build cache, `_decimal` relocation, 3.14+ bootstrap core, `static_bootstrap` zlib, `static_tiny` `_elementtree`

### Linux

- [ ] **`static_tiny` raises `ValueError` on Linux**
  - It disables `_scproxy`, which is only in `static` on macOS
  - Framework variants raise the same error; they should fail with a clear message instead
  - No Linux build of any 3.15 variant has been run

### Build Reliability

- [ ] **Resume interrupted builds**
  - If a build fails partway through (e.g., network issue during download), resume from the last successful step
  - Track build state in a checkpoint file
  - Avoid re-downloading/re-extracting already completed steps

- [ ] **Build manifest**
  - Generate a JSON/YAML manifest recording:
    - Exact versions of Python and dependencies
    - Source archive checksums
    - Build options and configuration
    - Timestamps
    - Platform/architecture info
  - Enables reproducibility auditing and build verification

## Medium

### Dependencies

- [ ] **Static libmpdec builder for 3.16**
  - Builds use CPython's bundled libmpdec, which is slated for removal in 3.16
  - Add an `MpdecimalBuilder` like `OpensslBuilder`, so `_decimal` stays relocatable without a system libmpdec

### Build Reliability

- [ ] **Build cache key ignores build options**
  - The key is version, build type and config only
  - Changing `--optimize`, `--cfg-opts`, `--install` or `--optimize-bytecode` still counts as a cache hit

### Workflow

- [ ] **Custom post-build hooks**
  - Run user-defined scripts after build completion
  - Use cases: copy to deployment location, run custom tests, trigger CI/CD
  - Configure via `--post-hook SCRIPT` or config file

- [ ] **Config presets**
  - Save custom configurations to files for reuse across projects
  - Beyond the built-in static_mid, shared_max, etc.
  - Load with `--preset FILE` or from `.buildpy.toml`
  - Share configurations across team/organization

## Low

### Maintenance

- [ ] **Bump patch versions in `DEFAULT_PY_VERSIONS`**
  - Lists 3.13.11, 3.12.12, 3.11.14; python.org has 3.13.16, 3.12.15, 3.11.15

- [ ] **README: framework builds**
  - "Framework Builds (macOS only)" still says "Not yet implemented"; `framework_mid` and `framework_max` now build and relocate on 3.15.1

- [ ] **`shared_vanilla` moves `_asyncio` to shared on 3.15**
  - Upstream 3.15 builds `_asyncio` static for performance (gh-136669); it still works shared

### Platform-Specific

- [ ] **macOS universal binaries**
  - Build fat binaries containing both x86_64 and arm64 architectures
  - Use `lipo` to combine architecture-specific builds
  - Useful for distributing single binaries that work on Intel and Apple Silicon

### Future Considerations

- [ ] **Cross-compilation support**
  - Build Python for different target architectures
  - e.g., building ARM64 binaries on x86_64 host

- [ ] **Container/Docker integration**
  - Generate Dockerfiles for reproducible builds
  - Build inside containers for isolation

- [ ] **Code signing** (macOS)
  - Sign built binaries for Gatekeeper compliance
  - Support for Developer ID and ad-hoc signing
