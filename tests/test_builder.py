import pytest
from pathlib import Path
from unittest.mock import Mock, patch
import hashlib

from buildpy import (
    DEFAULT_PY_VERSIONS,
    Builder,
    Bzip2Builder,
    DownloadError,
    ExtractionError,
    OpensslBuilder,
    Project,
    PythonBuilder,
    WindowsEmbeddablePythonBuilder,
    XzBuilder,
)

class TestBuilder:
    @pytest.fixture
    def builder(self):
        """Create a basic builder instance for testing"""
        class ConcreteBuilder(Builder):
            name = "test"
            version = "1.0.0"
            download_archive_template = "test-{ver}.tar.gz"
            download_url_template = "https://example.com/test-{ver}.tar.gz"
            depends_on = []
            lib_products = []

        return ConcreteBuilder()

    @pytest.fixture
    def mock_project(self, tmp_path):
        """Create a Project instance using temporary directory"""
        project = Project()
        project.cwd = tmp_path
        project.build = tmp_path / "build"
        project.downloads = project.build / "downloads"
        project.src = project.build / "src"
        project.install = project.build / "install"
        return project

    def test_builder_initialization(self, builder):
        """Test basic builder initialization"""
        assert builder.name == "test"
        assert builder.version == "1.0.0"
        assert builder.download_url == "https://example.com/test-1.0.0.tar.gz"

    def test_src_dir_property(self, builder):
        """Test src_dir property returns correct path"""
        expected = builder.project.src / "test-1.0.0"
        assert builder.src_dir == expected

    # @patch('buildpy.urlretrieve')
    # @patch('buildpy.tarfile.is_tarfile', return_value=True)
    # @patch('buildpy.tarfile.open')
    # def test_setup_downloads_and_extracts(self, mock_tarfile, mock_is_tarfile, 
    #                                     mock_urlretrieve, builder, mock_project):
    #     """Test setup downloads and extracts archive"""
    #     builder.project = mock_project
    #     builder.project.setup()
        
    #     # Mock the tarfile context manager
    #     mock_tar = Mock()
    #     mock_tarfile.return_value.__enter__.return_value = mock_tar
        
    #     # Run setup
    #     builder.setup()
        
    #     # Verify download occurred
    #     mock_urlretrieve.assert_called_once()
    #     download_url = mock_urlretrieve.call_args[0][0]
    #     assert download_url == builder.download_url
        
    #     # Verify extraction occurred
    #     mock_tarfile.assert_called_once()
    #     mock_tar.extractall.assert_called_once()

    # def test_setup_creates_directories(self, builder, mock_project):
    #     """Test setup creates required directories"""
    #     builder.project = mock_project
        
    #     # Run setup
    #     with patch('buildpy.Builder.download'), \
    #          patch('buildpy.Builder.extract'):
    #         builder.setup()
        
    #     # Verify directories were created
    #     assert builder.project.build.exists()
    #     assert builder.project.downloads.exists()
    #     assert builder.project.install.exists()
    #     assert builder.project.src.exists()

    def test_setup_skips_extract_if_already_built(self, builder, mock_project):
        """Test setup skips extraction when this version is already installed"""
        builder.project = mock_project
        builder.prefix.mkdir(parents=True)
        builder.version_stamp.write_text(builder.version)
        
        # Run setup
        with patch('buildpy.Builder.download') as mock_download, \
             patch('buildpy.Builder.extract') as mock_extract:
            builder.setup()
            
            # Verify download occurred but extract didn't
            mock_download.assert_called_once()
            mock_extract.assert_not_called()

    def test_setup_raises_on_extract_failure(self, builder, mock_project):
        """Test setup raises ExtractionError if extraction fails"""
        builder.project = mock_project

        with patch('buildpy.Builder.download'), \
             patch('buildpy.Builder.extract'), \
             patch.object(builder, 'lib_products_exist', return_value=False), \
             pytest.raises(ExtractionError):
            builder.setup()

DEPENDENCY_BUILDERS = [OpensslBuilder, Bzip2Builder, XzBuilder]


@pytest.fixture(params=DEPENDENCY_BUILDERS, ids=lambda c: c.name)
def built_dependency(request, tmp_path):
    """a dependency builder whose lib_products exist at its prefix"""
    project = Project()
    project.install = tmp_path / "install"
    project.src = tmp_path / "src"
    project.downloads = tmp_path / "downloads"
    builder = request.param(project=project)
    for lib in builder.lib_products:
        path = builder.prefix / "lib" / lib
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return builder


class TestVersionStamp:
    def test_matching_stamp_counts_as_built(self, built_dependency):
        built_dependency.version_stamp.write_text(built_dependency.version)
        assert built_dependency.lib_products_exist()

    def test_older_release_is_rebuilt(self, built_dependency):
        built_dependency.version_stamp.write_text("0.0.1")
        assert not built_dependency.lib_products_exist()

    def test_missing_stamp_is_rebuilt(self, built_dependency):
        # installs from before the stamp existed
        assert not built_dependency.lib_products_exist()

    def test_process_writes_stamp(self, built_dependency):
        steps = ["pre_process", "setup", "configure", "build", "install", "clean", "post_process"]
        with patch.multiple(built_dependency, **{s: Mock() for s in steps}):
            built_dependency.process()
        assert built_dependency.version_stamp.read_text() == built_dependency.version

    def test_setup_clears_stale_prefix(self, built_dependency):
        stale = built_dependency.prefix / "lib" / "engines-1.1"
        stale.mkdir()
        built_dependency.version_stamp.write_text("0.0.1")
        with patch.object(built_dependency, "fetch", return_value=Path("archive.tar.gz")), \
             patch.object(built_dependency, "extract", side_effect=lambda *a, **k: built_dependency.src_dir.mkdir(parents=True)):
            built_dependency.setup()
        assert not stale.exists()


def test_openssl_download_url():
    ver = OpensslBuilder.version
    assert OpensslBuilder().download_url == (
        f"https://github.com/openssl/openssl/releases/download/openssl-{ver}/openssl-{ver}.tar.gz"
    )

GOOD = b"archive bytes"
GOOD_SHA256 = hashlib.sha256(GOOD).hexdigest()


def fake_urlretrieve(content):
    def retrieve(url, filename):
        Path(filename).write_bytes(content)
        return str(filename), None

    return retrieve


class TestFetch:
    @pytest.fixture
    def builder(self, tmp_path):
        class PinnedBuilder(Builder):
            name = "pinned"
            version = "1.0"
            download_archive_template = "pinned-{ver}.tar.gz"
            download_url_template = "https://example.com/{archive}"
            checksums = {"1.0": GOOD_SHA256}
            depends_on = []
            lib_products = []

        project = Project()
        project.downloads = tmp_path / "downloads"
        project.downloads.mkdir()
        return PinnedBuilder(project=project)

    def test_fresh_download_verified(self, builder):
        with patch("buildpy.urlretrieve", side_effect=fake_urlretrieve(GOOD)):
            archive = builder.fetch()
        assert archive.read_bytes() == GOOD

    def test_fresh_download_mismatch_fails_and_is_removed(self, builder):
        with patch("buildpy.urlretrieve", side_effect=fake_urlretrieve(b"tampered")):
            with pytest.raises(DownloadError):
                builder.fetch()
        assert not (builder.project.downloads / builder.download_archive).exists()

    def test_cached_archive_verified_without_network(self, builder):
        (builder.project.downloads / builder.download_archive).write_bytes(GOOD)
        with patch("buildpy.urlretrieve") as retrieve:
            builder.fetch()
        retrieve.assert_not_called()

    def test_cached_archive_mismatch_is_redownloaded(self, builder):
        cached = builder.project.downloads / builder.download_archive
        cached.write_bytes(b"truncated")
        with patch("buildpy.urlretrieve", side_effect=fake_urlretrieve(GOOD)) as retrieve:
            builder.fetch()
        retrieve.assert_called_once()
        assert cached.read_bytes() == GOOD

    def test_unpinned_version_warns(self, builder, caplog):
        builder.version = "2.0"
        with patch("buildpy.urlretrieve", side_effect=fake_urlretrieve(b"anything")):
            builder.fetch()
        assert "not verified" in caplog.text


@pytest.mark.parametrize(
    "builder_class, version",
    [
        (OpensslBuilder, OpensslBuilder.version),
        (Bzip2Builder, Bzip2Builder.version),
        (XzBuilder, XzBuilder.version),
        (WindowsEmbeddablePythonBuilder, WindowsEmbeddablePythonBuilder.version),
        *[(PythonBuilder, v) for v in DEFAULT_PY_VERSIONS.values()],
    ],
)
def test_default_versions_have_pinned_sha256(builder_class, version):
    checksum = builder_class.checksums.get(version, "")
    assert len(checksum) == 64 and all(c in "0123456789abcdef" for c in checksum)
