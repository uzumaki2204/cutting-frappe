"""Index Cutting Record by device for Factory Device link checks."""


def execute():
    from cutting.install import ensure_record_device_index

    ensure_record_device_index()
