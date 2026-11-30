<?php

namespace Tests\Feature;

use App\Models\User;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Notifications\Notification;
use Tests\TestCase;

class NotificationPollingTest extends TestCase
{
    use RefreshDatabase;

    public function test_notification_polling_requires_authentication(): void
    {
        $this->getJson('/notifications/latest')->assertUnauthorized();
    }

    public function test_notification_polling_only_returns_current_user_notifications(): void
    {
        $user = User::factory()->create();
        $otherUser = User::factory()->create();

        $user->notify(new TestLeafNotification());
        $otherUser->notify(new TestLeafNotification());

        $this->actingAs($user)
            ->getJson('/notifications/latest')
            ->assertOk()
            ->assertJsonPath('unread_count', 1)
            ->assertJsonCount(1, 'notifications')
            ->assertJsonPath('notifications.0.title', 'Leaf analysis completed')
            ->assertJsonPath('notifications.0.read', false);
    }
}

class TestLeafNotification extends Notification
{
    public function via(object $notifiable): array
    {
        return ['database'];
    }

    public function toDatabase(object $notifiable): array
    {
        return [
            'title' => 'Leaf analysis completed',
            'message' => 'Test prediction completed',
            'url' => '/dashboard',
        ];
    }
}
