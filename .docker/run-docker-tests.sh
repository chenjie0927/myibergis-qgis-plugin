#!/usr/bin/env bash
# """
# This file is part of IberGIS
# The program is free software: you can redistribute it and/or modify it under the terms of the GNU
# General Public License as published by the Free Software Foundation, either version 3 of the License,
# or (at your option) any later version.
# """

set -e

pushd /usr/src/ibergis_qgis_plugin
xvfb-run pytest
popd
