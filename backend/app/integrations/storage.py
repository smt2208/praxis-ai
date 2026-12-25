import asyncio
import base64
import io
from uuid import uuid4

import boto3
from botocore.config import Config
from fastapi import HTTPException
from PIL import Image


def storage_client(settings):
    return boto3.client(
        "s3",
        region_name=settings.aws_s3_region,
        config=Config(
            signature_version="s3v4",
            connect_timeout=4,
            read_timeout=12,
            retries={"max_attempts": 1},
        ),
    )


def prefix(user_id, cid):
    return f"praxis-v2/{user_id}/{cid}/"


# Compare the declared MIME type with the decoded image before uploading it.
def validate_image(uri):
    try:
        header, encoded = uri.split(",", 1)
        if len(encoded) > 8 * 1024 * 1024:
            raise HTTPException(413, "Images must be under 6 MB each.")
        data = base64.b64decode(encoded, validate=True)
        with Image.open(
            io.BytesIO(data), formats=["JPEG", "PNG", "WEBP", "GIF"]
        ) as image:
            mime = Image.MIME[image.format]
            if header != f"data:{mime};base64" or image.width * image.height > 25000000:
                raise ValueError
            image.verify()
        return data, mime
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            422, "Choose a valid JPEG, PNG, WebP or GIF image."
        ) from None


async def upload_images(state, user_id, cid, images):
    if not images:
        return []
    if len(images) > state.settings.max_images:
        raise HTTPException(422, "Too many images.")
    if not state.s3:
        raise HTTPException(503, "Image uploads require S3 configuration.")
    files = await asyncio.to_thread(lambda: [validate_image(uri) for uri in images])
    keys = []
    try:
        for data, mime in files:
            key = prefix(user_id, cid) + str(uuid4())
            await asyncio.to_thread(
                state.s3.put_object,
                Bucket=state.settings.aws_s3_bucket,
                Key=key,
                Body=data,
                ContentType=mime,
            )
            keys.append(key)
        return keys
    except asyncio.CancelledError:
        await remove_images(state, keys)
        raise
    except Exception:
        await remove_images(state, keys)
        raise HTTPException(502, "Could not store images.") from None


def signed_urls(state, user_id, cid, keys):
    if not state.s3:
        return []
    return [
        state.s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": state.settings.aws_s3_bucket, "Key": key},
            ExpiresIn=1800,
        )
        for key in keys
        if key.startswith(prefix(user_id, cid))
    ]


# Historical keys may refer to deleted objects. Only sign images still present in this chat.
async def available_images(state, user_id, cid, keys):
    if not state.s3:
        return []
    available = []
    for key in keys:
        if key.startswith(prefix(user_id, cid)):
            try:
                await asyncio.to_thread(
                    state.s3.head_object, Bucket=state.settings.aws_s3_bucket, Key=key
                )
                available.append(key)
            except Exception:
                continue
    return signed_urls(state, user_id, cid, available)


async def remove_images(state, keys):
    if keys and not state.s3:
        raise HTTPException(503, "S3 is required to remove stored images.")
    for i in range(0, len(keys), 1000):
        result = await asyncio.to_thread(
            state.s3.delete_objects,
            Bucket=state.settings.aws_s3_bucket,
            Delete={"Objects": [{"Key": key} for key in keys[i : i + 1000]]},
        )
        if result.get("Errors"):
            raise HTTPException(502, "Image cleanup failed. Retry deletion.")
