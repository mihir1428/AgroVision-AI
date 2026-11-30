<?php

namespace App\Http\Controllers;

use Illuminate\Http\JsonResponse;
use Illuminate\Http\RedirectResponse;
use Illuminate\Http\Request;
use Illuminate\Notifications\DatabaseNotification;

class NotificationController extends Controller
{
    public function latest(Request $request): JsonResponse
    {
        $user = $request->user();
        $notifications = $user->notifications()->latest()->limit(6)->get()
            ->map(static function (DatabaseNotification $notification): array {
                $data = $notification->data;

                return [
                    'id' => $notification->id,
                    'title' => __((string) ($data['title'] ?? 'AgroVision update')),
                    'message' => \App\Support\LocalizedNotification::message($data),
                    'url' => (string) ($data['url'] ?? '/dashboard'),
                    'time' => $notification->created_at?->diffForHumans(),
                    'read' => $notification->read_at !== null,
                ];
            })->values();

        return response()->json([
            'unread_count' => $user->unreadNotifications()->count(),
            'notifications' => $notifications,
        ])->header('Cache-Control', 'private, no-store');
    }

    public function read(Request $request, DatabaseNotification $notification): JsonResponse|RedirectResponse
    {
        abort_unless(
            $notification->notifiable_id === $request->user()->id
            && $notification->notifiable_type === get_class($request->user()),
            403
        );

        $notification->markAsRead();

        if ($request->expectsJson()) {
            return response()->json([
                'ok' => true,
                'unread_count' => $request->user()->unreadNotifications()->count(),
            ]);
        }

        return back();
    }

    public function readAll(Request $request): RedirectResponse
    {
        $request->user()->unreadNotifications->markAsRead();

        return back()->with('success', __('Notifications marked as read.'));
    }
}
