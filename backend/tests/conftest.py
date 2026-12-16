"""Tests gebruiken altijd een lege datamap, dus nooit echte patiëntgegevens."""
import os
import tempfile

os.environ['DIGITAL_TWIN_DATA'] = tempfile.mkdtemp()
