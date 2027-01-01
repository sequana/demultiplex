import subprocess

import pytest
import yaml
from click.testing import CliRunner
from sequana_pipetools import SequanaManager

from sequana_pipelines.demultiplex.main import main

from . import test_dir

samplesheet = f"{test_dir}/data/SampleSheet_bclconvert.csv"
bcldir = f"{test_dir}/data/bcl"


def init_pipeline(working_directory, *extra):
    args = ["--bcl-directory", bcldir, "--sample-sheet", samplesheet, "--merging-strategy", "merge"]
    args += ["--working-directory", str(working_directory), "--force", "--use-bcl-convert", *extra]
    results = CliRunner().invoke(main, args)
    assert results.exit_code == 0, results.output


def test_log_directory_is_inside_working_directory(tmp_path, monkeypatch):
    # teardown is intercepted so that no container image gets downloaded
    seen = {}
    monkeypatch.setattr(SequanaManager, "teardown", lambda self, **kwargs: seen.update(args=self.options.apptainer_args))
    monkeypatch.chdir(tmp_path)
    working_directory = tmp_path / "work"

    init_pipeline(working_directory, "--apptainer-prefix", str(tmp_path / "images"))

    log_dir = working_directory / "bcl_convert_logs"
    assert log_dir.is_dir()
    assert f"--bind {log_dir}:/var/log/bcl-convert" in seen["args"]
    assert not (tmp_path / "bcl_convert_logs").exists()


@pytest.mark.parametrize("flags,expected", [([], "false"), (["--strict-mode"], "true")])
def test_strict_mode_is_passed_to_bcl_convert(tmp_path, flags, expected):
    init_pipeline(tmp_path, *flags)

    cmd = ["snakemake", "-s", "demultiplex.rules", "--dry-run", "--printshellcmds", "--cores", "1"]
    stdout = subprocess.run(cmd, cwd=tmp_path, capture_output=True, text=True, check=True).stdout

    assert f"--strict-mode {expected}" in stdout


def test_strict_mode_is_not_set_for_bcl2fastq(tmp_path):
    init_pipeline(tmp_path, "--strict-mode")

    config = yaml.safe_load((tmp_path / "config.yaml").read_text())

    assert "strict_mode" not in config["bcl2fastq"]
    assert config["bclconvert"]["strict_mode"] is True


def test_config_passes_schema_validation(tmp_path, caplog):
    init_pipeline(tmp_path)

    assert "Schema validation failed" not in caplog.text
