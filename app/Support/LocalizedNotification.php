<?php

namespace App\Support;

class LocalizedNotification
{
    public static function message(array $data): string
    {
        if (app()->getLocale() !== 'bn') {
            return (string) ($data['message'] ?? '');
        }

        if (($data['status'] ?? '') === 'completed') {
            $confidence = isset($data['confidence']) ? number_format((float) $data['confidence'] * 100, 1) . '%' : '';
            return __('Analysis completed. Open the result to view details.') .
                ($confidence ? ' (' . $confidence . ')' : '');
        }

        if (($data['status'] ?? '') === 'failed') {
            return __('The AI analysis could not be completed. You can retry the same image.');
        }

        return __((string) ($data['message'] ?? ''));
    }
}
