# Copyright 2018-2021 Alvaro Bartolome, alvarobartt @ GitHub
# See LICENSE for details.

"""The package's data files, found with :mod:`importlib.resources`."""

from importlib.resources import files


def resource_filename(package: str, path: str) -> str:
    return str(files(package).joinpath(*path.split("/")))


def resource_exists(package: str, path: str) -> bool:
    return files(package).joinpath(*path.split("/")).is_file()
