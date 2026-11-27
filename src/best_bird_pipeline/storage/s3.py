"""Reusable AWS S3 storage operations."""

from __future__ import annotations

import json
import logging
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

import boto3
import pandas as pd
import pyarrow as pa
from botocore.exceptions import ClientError

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


logger = logging.getLogger(__name__)


class S3Storage:
    """Provide reusable read and write operations for an S3 bucket."""

    def __init__(
        self,
        bucket_name: str,
        region_name: str = "eu-central-1",
        client: S3Client | None = None,
    ) -> None:
        """Initialize the S3 storage client."""

        self.bucket_name = bucket_name

        self.client = (
            client
            if client is not None
            else boto3.client("s3", region_name=region_name)
        )

    def object_exists(self, key: str) -> bool:
        """Check whether an object exists in the bucket."""

        try:
            self.client.head_object(
                Bucket=self.bucket_name,
                Key=key,
            )

        except ClientError as exc:
            error_code = exc.response["Error"]["Code"]

            if error_code in {"404", "NoSuchKey", "NotFound"}:
                return False

            raise

        return True

    def list_objects(self, prefix: str = "") -> list[str]:
        """Return all object keys matching a prefix."""

        paginator = self.client.get_paginator("list_objects_v2")

        keys = []

        for page in paginator.paginate(
            Bucket=self.bucket_name,
            Prefix=prefix,
        ):
            for obj in page.get("Contents", []):
                keys.append(obj["Key"])

        return keys

    def write_bytes(
        self,
        data: bytes,
        key: str,
        content_type: str = "application/octet-stream",
    ) -> None:
        """Write binary data to an S3 object."""

        self.client.put_object(
            Bucket=self.bucket_name,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

        logger.info(
            "Wrote %s bytes to s3://%s/%s",
            len(data),
            self.bucket_name,
            key,
        )

    def read_bytes(self, key: str) -> bytes:
        """Read an S3 object as binary data."""

        response = self.client.get_object(
            Bucket=self.bucket_name,
            Key=key,
        )

        body = response["Body"]

        try:
            data = body.read()
        finally:
            body.close()

        logger.info(
            "Read %s bytes from s3://%s/%s",
            len(data),
            self.bucket_name,
            key,
        )

        return data

    def write_parquet(
        self,
        dataframe: pd.DataFrame,
        key: str,
        compression: str = "snappy",
        schema: pa.Schema | None = None,
    ) -> None:
        """Write a DataFrame as a Parquet object to S3."""

        buffer = BytesIO()

        dataframe.to_parquet(
            buffer,
            engine="pyarrow",
            compression=compression,
            index=False,
            schema=schema,
        )

        self.write_bytes(
            data=buffer.getvalue(),
            key=key,
            content_type="application/vnd.apache.parquet",
        )

    def read_parquet(self, key: str) -> pd.DataFrame:
        """Read a Parquet object into a DataFrame."""

        data = self.read_bytes(key)

        with BytesIO(data) as buffer:
            return pd.read_parquet(
                buffer,
                engine="pyarrow",
                dtype_backend="pyarrow",
            )

    def write_json(
        self,
        data: dict[str, Any],
        key: str,
    ) -> None:
        """Serialize a dictionary and store it as JSON."""

        json_data = json.dumps(
            data,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        ).encode("utf-8")

        self.write_bytes(
            data=json_data,
            key=key,
            content_type="application/json",
        )

    def read_json(self, key: str) -> dict[str, Any]:
        """Read a JSON object from S3."""

        data = self.read_bytes(key)
        result = json.loads(data.decode("utf-8"))

        if not isinstance(result, dict):
            raise TypeError(f"Expected a JSON object at {key}.")

        return result

    def upload_file(
        self,
        file_path: Path,
        key: str,
    ) -> None:
        """Upload a local file to S3."""

        self.client.upload_file(
            Filename=str(file_path),
            Bucket=self.bucket_name,
            Key=key,
        )

        logger.info(
            "Uploaded %s to s3://%s/%s",
            file_path,
            self.bucket_name,
            key,
        )

    def download_file(
        self,
        key: str,
        file_path: Path,
    ) -> None:
        """Download an S3 object to a local file."""

        file_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.client.download_file(
            Bucket=self.bucket_name,
            Key=key,
            Filename=str(file_path),
        )

        logger.info(
            "Downloaded s3://%s/%s to %s",
            self.bucket_name,
            key,
            file_path,
        )
