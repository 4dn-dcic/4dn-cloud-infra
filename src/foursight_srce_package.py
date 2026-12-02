"""Build the SRCE Chalice artifact with its own locked Python environment."""

from argparse import Namespace
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


PROJECT_DIR = Path(__file__).resolve().parents[1]
PACKAGE_PROJECT = Path('foursight_development/srce-package')


def build_with_core(config, args, options):
    """Use the selected environment's core to export SMaHT requirements and package."""
    from foursight_core.package import PackageDeploy

    class SRCEPackageDeploy(PackageDeploy):
        CONFIG_BASE = config
        config_dir = os.getcwd()

    # The core classifier recognizes SMaHT's package group under this target.
    package_args = Namespace(**dict(vars(args), stack='foursight-smaht'))
    SRCEPackageDeploy.build_config_and_package(package_args, **options)


@contextmanager
def build_pinned_package(config, args, api_source_cidrs, **options):
    """Yield a fresh artifact for SAM edits and publish it only after those edits succeed."""
    from .foursight_api_policy import apply_to_chalice_config

    package_project = PROJECT_DIR / PACKAGE_PROJECT
    python = package_project / '.venv/bin/python'
    if not python.is_file():
        raise RuntimeError(
            f'Set up the Python 3.11 SRCE package environment at {package_project}/.venv '
            'as documented in docs/source/deploy_srce.rst.')

    destination = Path(options.pop('output_file') or args.output_file).resolve()
    merge_template = options.pop('merge_template') or args.merge_template
    merge_template = str(Path(merge_template).resolve()) if merge_template else None
    # Core only checks whether this mapping is present. It does not use any credential values.
    options['trial_creds'] = {'trial': True} if options.get('trial_creds') else None
    env = os.environ.copy()
    env['VIRTUAL_ENV'] = str(python.parent.parent)
    env['PATH'] = os.pathsep.join([str(python.parent), env.get('PATH', os.defpath)])
    env['PYTHONPATH'] = os.pathsep.join(filter(None, [str(PROJECT_DIR), env.get('PYTHONPATH')]))

    with TemporaryDirectory(prefix='foursight-srce-') as workdir:
        work = Path(workdir)
        chalice_config_dir = work / '.chalice'
        chalice_config_dir.mkdir()
        for name in ('policy-dev.json', 'policy-prod.json', 'overrides.json'):
            shutil.copy2(PROJECT_DIR / '.chalice' / name, chalice_config_dir)
        shutil.copy2(PROJECT_DIR / 'app.py', work)
        check_setup = PROJECT_DIR / 'check_setup.json'
        if check_setup.is_file():
            shutil.copy2(check_setup, work)
        for name in ('pyproject.toml', 'poetry.lock'):
            shutil.copy2(package_project / name, work)
        shutil.copytree(PROJECT_DIR / 'vendor', work / 'vendor')
        apply_to_chalice_config(config, str(chalice_config_dir), api_source_cidrs)

        output = work / 'package'
        package_args = dict(stack=args.stack, stage=args.stage, trial=args.trial,
                            output_file=str(output), merge_template=merge_template)
        subprocess.run([str(python), '-m', 'src.foursight_srce_package'], cwd=work, env=env,
                       input=json.dumps([config, package_args, options]), text=True, check=True)
        archive = output / 'deployment.zip'
        requirements = work / 'requirements.txt'
        if not requirements.is_file() or not requirements.stat().st_size:
            raise RuntimeError('Poetry did not export the SRCE package requirements.')
        if not archive.is_file() or not (output / 'sam.yaml').is_file():
            raise RuntimeError('Chalice did not produce a fresh SRCE SAM template and deployment archive.')

        pruning = getattr(args, 'prune_kwargs', None) or {}
        if not pruning.get('skip_prune'):
            command = [str(PROJECT_DIR / 'scripts/prune_chalice_package.sh'), '--keep-deployment-deps']
            for option, flag in (('dry_run', '--dry-run'), ('report', '--report')):
                if pruning.get(option):
                    command.append(flag)
            if pruning.get('variant') is not None:
                command.extend(['--variant', pruning['variant']])
            subprocess.run([*command, str(archive)], check=True)

        yield output
        shutil.copytree(output, destination, dirs_exist_ok=True)


def main():
    """Run only the Chalice build in the isolated interpreter."""
    if sys.version_info[:2] != (3, 11):
        raise RuntimeError('The SRCE package environment must use Python 3.11.')
    from importlib.metadata import version
    import tomllib

    with open('poetry.lock', 'rb') as lock:
        versions = {package['name']: package['version'] for package in tomllib.load(lock)['package']}
    for name in ('foursight-core', 'foursight-smaht', 'chalice', 'awscli'):
        if version(name) != versions[name]:
            raise RuntimeError(f'The SRCE package environment needs {name}=={versions[name]}. Reinstall from its lock.')

    config, args, options = json.load(sys.stdin)
    build_with_core(config, Namespace(**args), options)


if __name__ == '__main__':
    main()
