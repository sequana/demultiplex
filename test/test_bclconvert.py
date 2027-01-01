import os
import shutil
import subprocess

import pandas as pd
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
    monkeypatch.setattr(
        SequanaManager, "teardown", lambda self, **kwargs: seen.update(args=self.options.apptainer_args)
    )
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


@pytest.mark.skipif(
    not (shutil.which("apptainer") and os.environ.get("SEQUANA_SINGULARITY_PREFIX")),
    reason="needs apptainer and SEQUANA_SINGULARITY_PREFIX to store the container images",
)
def test_full(tmp_path):
    init_pipeline(tmp_path, "--apptainer-prefix", os.environ["SEQUANA_SINGULARITY_PREFIX"])

    subprocess.run(["bash", "demultiplex.sh"], cwd=tmp_path, check=True)

    demux = pd.read_csv(tmp_path / "Reports" / "Demultiplex_Stats.csv")
    assert dict(zip(demux["SampleID"], demux["# Reads"])) == {"Sample1": 333, "Sample2": 333, "Undetermined": 334}
    assert (tmp_path / "TEST" / "Sample1_S1_R1_001.fastq.gz").exists()
    assert (tmp_path / "summary.html").exists()
    assert (tmp_path / "multiqc" / "multiqc_report.html").exists()


def test_local_bcl_convert_gets_a_writable_log_directory(tmp_path):
    # a local bcl-convert may be a wrapper around a container, as installed by damona.
    # It then needs /var/log/bcl-convert to be bound to a writable directory.
    working_directory = tmp_path / "work"
    init_pipeline(working_directory)

    stub = tmp_path / "bin" / "bcl-convert"
    stub.parent.mkdir()
    stub.write_text('#!/bin/sh\nmkdir -p Reports\necho "$SINGULARITY_BINDPATH" > Reports/Demultiplex_Stats.csv\n')
    stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{stub.parent}:{os.environ['PATH']}", "SINGULARITY_BINDPATH": "/opt"}

    cmd = ["snakemake", "-s", "demultiplex.rules", "--cores", "1", "Reports/Demultiplex_Stats.csv"]
    # the exit status is ignored: the onsuccess section needs the outputs of the other rules
    subprocess.run(cmd, cwd=working_directory, env=env)

    bindpath = (working_directory / "Reports" / "Demultiplex_Stats.csv").read_text().strip()
    assert bindpath == f"{working_directory}/bcl_convert_logs:/var/log/bcl-convert,/opt"
    assert (working_directory / "bcl_convert_logs").is_dir()
