@props(['href', 'label' => __('Back')])
<a href="{{ $href }}" {{ $attributes->merge(['class' => 'btn secondary btn-back']) }}><span aria-hidden="true">←</span> <span>{{ $label }}</span></a>
