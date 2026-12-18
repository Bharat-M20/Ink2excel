"""Image validation and loading engine for Ink2Excel."""

from dataclasses import dataclass
from pathlib import Path
from typing import Set, Tuple
from PIL import Image, ImageOps, UnidentifiedImageError

SUPPORTED_EXTENSIONS: Set[str] = {".jpg", ".jpeg", ".png"}
MIN_DIMENSION_PIXELS: int = 50
MAX_DIMENSION_PIXELS: int = 15000
MAX_FILE_SIZE_BYTES: int = 50 * 1024 * 1024  # 50 MB limit for safety


class ImageValidationError(Exception):
    """Base class for image validation errors with user-friendly messages."""
    pass


class UnsupportedFormatError(ImageValidationError):
    """Raised when the file format is not supported."""
    pass


class CorruptedImageError(ImageValidationError):
    """Raised when the image file is corrupted or cannot be parsed."""
    pass


class ImageSizeError(ImageValidationError):
    """Raised when image dimensions or file size are out of acceptable bounds."""
    pass


@dataclass
class ImageMetadata:
    """Metadata for a validated image."""
    path: Path
    filename: str
    format: str
    width: int
    height: int
    file_size_bytes: int

    @property
    def aspect_ratio(self) -> float:
        return self.width / max(1, self.height)

    @property
    def formatted_resolution(self) -> str:
        return f"{self.width} × {self.height} px"

    @property
    def formatted_file_size(self) -> str:
        size = self.file_size_bytes
        if size < 1024:
            return f"{size} B"
        elif size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        else:
            return f"{size / (1024 * 1024):.1f} MB"


def format_file_size(size_bytes: int) -> str:
    """Format bytes into readable string."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def validate_image(file_path: Path | str) -> ImageMetadata:
    """
    Validate that an image exists, has a supported format, is uncorrupted,
    and has readable dimensions.

    Raises:
        FileNotFoundError: If the file does not exist.
        UnsupportedFormatError: If the extension or format is unsupported.
        CorruptedImageError: If the image cannot be decoded.
        ImageSizeError: If dimensions or file size are invalid.
    """
    path = Path(file_path).resolve()

    if not path.exists():
        raise FileNotFoundError(f"The selected file was not found:\n{path}")

    if not path.is_file():
        raise ImageValidationError(f"The path does not point to a valid file:\n{path}")

    # Check extension
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFormatError(
            f"Unsupported file format '{suffix}'.\n"
            f"Please choose a JPG, JPEG, or PNG image."
        )

    # Check file size
    file_size = path.stat().st_size
    if file_size == 0:
        raise ImageSizeError("The selected file is empty (0 bytes). Please choose a valid image.")

    if file_size > MAX_FILE_SIZE_BYTES:
        raise ImageSizeError(
            f"The image is too large ({format_file_size(file_size)}).\n"
            f"Maximum allowed size is {format_file_size(MAX_FILE_SIZE_BYTES)}."
        )

    # Validate image decoding & structure using Pillow
    try:
        with Image.open(path) as img:
            img_format = img.format or ""
            if img_format.upper() not in {"JPEG", "PNG"}:
                raise UnsupportedFormatError(
                    f"File has a '{img_format}' format, but only JPG, JPEG, and PNG images are supported."
                )
            # Verify stream integrity
            img.verify()

        # Reopen to read dimensions and force pixel decode (verify() closes/invalidates the handle)
        with Image.open(path) as img:
            img.load()
            # Apply EXIF rotation if present (e.g. photos from smartphone cameras)
            try:
                img = ImageOps.exif_transpose(img)
            except Exception:
                pass  # Ignore EXIF errors if metadata is malformed

            width, height = img.size

            if width < MIN_DIMENSION_PIXELS or height < MIN_DIMENSION_PIXELS:
                raise ImageSizeError(
                    f"The image resolution is too small ({width}×{height} px).\n"
                    f"Minimum required dimensions are {MIN_DIMENSION_PIXELS}×{MIN_DIMENSION_PIXELS} px."
                )

            if width > MAX_DIMENSION_PIXELS or height > MAX_DIMENSION_PIXELS:
                raise ImageSizeError(
                    f"The image resolution is too large ({width}×{height} px).\n"
                    f"Maximum allowed dimension is {MAX_DIMENSION_PIXELS} px."
                )

    except UnidentifiedImageError:
        raise CorruptedImageError(
            "The file could not be recognized as an image.\n"
            "It may be corrupted or renamed from another format."
        )
    except (IOError, SyntaxError) as err:
        raise CorruptedImageError(
            f"The image file appears to be damaged or corrupted.\nError details: {err}"
        )

    return ImageMetadata(
        path=path,
        filename=path.name,
        format=img_format.upper(),
        width=width,
        height=height,
        file_size_bytes=file_size,
    )


def load_pil_image(file_path: Path | str) -> Image.Image:
    """Load a validated RGB PIL Image with EXIF orientation applied."""
    validate_image(file_path)
    img = Image.open(file_path)
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass
    return img.convert("RGB")
