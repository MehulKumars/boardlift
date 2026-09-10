"""The whole way from a video to a PDF, on a lecture drawn for this test."""

import shutil

import pytest

from boardlift.core import pdf, pipeline, presenter
from boardlift.core.job import Cancelled, Job
from boardlift.core.model import Options, Store

pytestmark = pytest.mark.slow


