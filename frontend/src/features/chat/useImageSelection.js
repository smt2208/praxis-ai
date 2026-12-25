import { useState, useRef, useCallback } from 'react';
import { compressImage } from '../../utils/imageCompressor';

const MAX_IMAGES = 5;

/**
 * Manages pending image selection, validation, compression, and max-5 capping.
 */
export function useImageSelection() {
  const [selectedImages, setSelectedImages] = useState([]);
  const imageInputRef = useRef(null);

  const handleImageSelect = useCallback(
    async (e) => {
      const files = Array.from(e.target.files || []);
      if (!files.length) return;

      const eligible = files
        .filter((f) => f.type.startsWith('image/'))
        .slice(0, MAX_IMAGES - selectedImages.length);

      for (const file of eligible) {
        try {
          const b64 = await compressImage(file);
          setSelectedImages((prev) => (prev.length < MAX_IMAGES ? [...prev, b64] : prev));
        } catch (err) {
          console.warn('[useImageSelection] Compression failed, using original:', err);
          const reader = new FileReader();
          reader.onload = (ev) =>
            setSelectedImages((prev) =>
              prev.length < MAX_IMAGES ? [...prev, ev.target.result] : prev
            );
          reader.readAsDataURL(file);
        }
      }

      // Reset the input so selecting the same file again fires another change event.
      if (e.target) e.target.value = '';
    },
    [selectedImages.length]
  );

  const removeImage = useCallback((index) => {
    setSelectedImages((prev) => prev.filter((_, i) => i !== index));
  }, []);

  const clearImages = useCallback(() => {
    setSelectedImages([]);
  }, []);

  return {
    selectedImages,
    imageInputRef,
    handleImageSelect,
    removeImage,
    clearImages,
  };
}
