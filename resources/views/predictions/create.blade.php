@extends('layouts.app')
@section('title', __('Scan Leaf'))

@section('content')
<section class="section">
    <div class="container narrow-wide">
        <div class="page-head">
            <div>
                
                <h1>{{ __('Scan Leaf') }}</h1>
                <p>{{ __('Use a clear leaf photo in good lighting.') }}</p>
            </div>
            <x-back-link :href="route('dashboard')" :label="__('Back to dashboard')" />
        </div>

        <div class="panel">
            <form method="POST" action="{{ route('predictions.store') }}" enctype="multipart/form-data">
                @csrf
                <label for="selected_crop">{{ __('Crop selection') }}</label>
                <select id="selected_crop" name="selected_crop" aria-describedby="crop-help">
                    <option value="">{{ __('Auto detect') }}</option>
                    @foreach(\App\Support\PredictionSafety::cropOptions() as $key => $name)
                        <option value="{{ $key }}" @selected(old('selected_crop') === $key)>{{ __($name) }}</option>
                    @endforeach
                </select>
                <p id="crop-help" class="small">{{ __('If you know the crop, select it. We will flag disagreement instead of forcing a diagnosis.') }}</p>
                @error('selected_crop')<p class="alert error">{{ $message }}</p>@enderror
                <div class="drop">
                    <div class="drop-icon">🌿</div>
                    <h3>{{ __('Upload Leaf Image') }}</h3>
                    

                    <div class="leaf-image-source-options">
                        <label for="gallery_image" class="btn secondary leaf-image-source-button">
                            🖼️ {{ __('Select Photo') }}
                        </label>
                        <label for="camera_image" class="btn leaf-image-source-button">
                            📷 {{ __('Take Photo') }}
                        </label>
                    </div>

                    {{-- Only the selected input submits the leaf_image field. --}}
                    <input
                        id="gallery_image"
                        class="leaf-image-source-input"
                        type="file"
                        name="leaf_image"
                        accept="image/jpeg,image/png,image/webp"
                        required
                    >
                    <input
                        id="camera_image"
                        class="leaf-image-source-input"
                        type="file"
                        accept="image/jpeg,image/png,image/webp"
                        capture="environment"
                    >
                    <p class="small" id="selectedImageName" aria-live="polite">{{ __('No image selected · JPG, PNG, WebP · maximum 8 MB') }}</p>
                </div>

                <div id="previewWrap" class="preview-wrap hidden">
                    <img id="preview" alt="Selected leaf image preview">
                </div>

                <button class="btn full" type="submit">{{ __('Analyze Leaf') }}</button>
            </form>
            <div class="notice">
                <p>{{ __('Supported Crops') }}: {{ __('Tomato, potato, maize, bell pepper, rice, mango and banana.') }} {{ __('Other crops may be misclassified.') }}</p>
                <strong>{{ __('Important:') }}</strong>
                {{ __('This system provides preliminary AI screening for supported classes.') }}
                {{ __('It does not replace laboratory diagnosis or professional agricultural advice.') }}
            </div>
        </div>
    </div>
</section>

<style>
.leaf-image-source-options {
    display: flex;
    justify-content: center;
    gap: 12px;
    flex-wrap: wrap;
    margin: 18px 0 10px;
}
.leaf-image-source-button {
    display: inline-flex;
    margin: 0;
    min-width: 185px;
    text-align: center;
    cursor: pointer;
}
.leaf-image-source-input {
    position: absolute;
    width: 1px;
    height: 1px;
    padding: 0;
    margin: 0;
    opacity: 0;
    overflow: hidden;
    pointer-events: none;
}
.leaf-image-source-input:focus-visible + .leaf-image-source-button {
    outline: 3px solid #239052;
}
@media (max-width: 520px) {
    .leaf-image-source-options {
        flex-direction: column;
    }
    .leaf-image-source-button {
        width: 100%;
    }
}
</style>

<script>
(function () {
    const gallery = document.getElementById('gallery_image');
    const camera = document.getElementById('camera_image');
    const previewWrap = document.getElementById('previewWrap');
    const preview = document.getElementById('preview');
    const selectedName = document.getElementById('selectedImageName');
    let previewUrl = null;

    function useImageSource(active, inactive) {
        const file = active.files && active.files[0];
        if (!file) return;

        // PHP receives precisely one multipart field named leaf_image.
        active.name = 'leaf_image';
        active.required = true;
        inactive.removeAttribute('name');
        inactive.required = false;
        inactive.value = '';

        if (previewUrl) URL.revokeObjectURL(previewUrl);
        previewUrl = URL.createObjectURL(file);
        preview.src = previewUrl;
        previewWrap.classList.remove('hidden');
        selectedName.textContent = file.name || @json(__('Leaf photo selected'));
    }

    gallery.addEventListener('change', function () {
        useImageSource(gallery, camera);
    });

    camera.addEventListener('change', function () {
        useImageSource(camera, gallery);
    });

    window.addEventListener('pagehide', function () {
        if (previewUrl) URL.revokeObjectURL(previewUrl);
    });
})();
</script>
@endsection
