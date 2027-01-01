#import <AppKit/AppKit.h>
#import <UserNotifications/UserNotifications.h>

void breview_fill_screen(void) {
    NSWindow *window = NSApp.mainWindow;
    NSString *wanted = [NSUserDefaults.standardUserDefaults stringForKey:@"AppleActionOnDoubleClick"];
    if ([wanted isEqualToString:@"None"]) return;
    if ([wanted isEqualToString:@"Minimize"]) [window performMiniaturize:nil];
    else [window performZoom:nil];
}

void breview_free_close_key(void) {
    for (NSMenuItem *menu in NSApp.mainMenu.itemArray)
        for (NSMenuItem *item in menu.submenu.itemArray)
            if (item.action == @selector(performClose:)) item.keyEquivalent = @"W";
}

static _Atomic int allowed = -1;
static _Atomic int waiting = 0;

static UNUserNotificationCenter *centre(void) {
    return NSBundle.mainBundle.bundleIdentifier ? UNUserNotificationCenter.currentNotificationCenter : nil;
}

void breview_mac_read(void) {
    UNUserNotificationCenter *centre_now = centre();
    if (!centre_now) return;
    waiting++;
    [centre_now getNotificationSettingsWithCompletionHandler:^(UNNotificationSettings *settings) {
        UNAuthorizationStatus status = settings.authorizationStatus;
        if (status == UNAuthorizationStatusDenied) allowed = 1;
        else if (status != UNAuthorizationStatusNotDetermined) allowed = 2;
        else if (allowed != -2) allowed = 0;
        waiting--;
    }];
}

void breview_mac_ask(void) {
    UNUserNotificationCenter *centre_now = centre();
    if (!centre_now) { allowed = 3; return; }
    allowed = -2;
    waiting++;
    [centre_now requestAuthorizationWithOptions:UNAuthorizationOptionAlert completionHandler:^(BOOL granted, NSError *error) {
        [centre_now getNotificationSettingsWithCompletionHandler:^(UNNotificationSettings *settings) {
            BOOL blocked = settings.authorizationStatus == UNAuthorizationStatusDenied;
            allowed = granted ? 2 : blocked || !error ? 1 : 3;
            waiting--;
        }];
    }];
}

void breview_mac_settings(void) {
    NSString *page = [@"x-apple.systempreferences:com.apple.Notifications-Settings.extension?id=" stringByAppendingString:NSBundle.mainBundle.bundleIdentifier ?: @""];
    [NSWorkspace.sharedWorkspace openURL:[NSURL URLWithString:page]];
}

int breview_mac_allows(void) { return allowed; }
_Bool breview_mac_busy(void) { return waiting > 0; }

void breview_to_front(void) {
    for (NSWindow *window in NSApp.windows) if (window.miniaturized) [window deminiaturize:nil];
    [NSApp activateIgnoringOtherApps:YES];
}

@interface Starter : NSObject <UNUserNotificationCenterDelegate>
@end

@implementation Starter
- (void)start:(NSString *)pull {
    NSString *folder = NSBundle.mainBundle.bundlePath.stringByDeletingLastPathComponent;
    if ([folder.lastPathComponent isEqualToString:@"build.noindex"]) folder = folder.stringByDeletingLastPathComponent;
    NSTask *task = [NSTask new];
    task.executableURL = [NSURL fileURLWithPath:@"/bin/zsh"];
    task.currentDirectoryURL = [NSURL fileURLWithPath:NSHomeDirectory()];
    task.arguments = [@[@"-lc", @"exec \"$0\" \"$@\" >\"$HOME/Library/Logs/breview.log\" 2>&1", [folder stringByAppendingPathComponent:@"run.sh"]] arrayByAddingObjectsFromArray:pull ? @[pull] : @[]];
    [task launchAndReturnError:nil];
    exit(0);
}
- (void)userNotificationCenter:(UNUserNotificationCenter *)from didReceiveNotificationResponse:(UNNotificationResponse *)response withCompletionHandler:(void (^)(void))done {
    done();
    NSArray<NSString *> *parts = [response.notification.request.identifier componentsSeparatedByString:@"|"];
    NSString *pull = parts.count == 3 && parts[2].integerValue > 0 ? [NSString stringWithFormat:@"%@#%@", parts[1], parts[2]] : nil;
    dispatch_async(dispatch_get_main_queue(), ^{ [self start:pull]; });
}
@end

void breview_start_again(void) {
    static Starter *starter;
    starter = [Starter new];
    [NSApplication sharedApplication];
    centre().delegate = starter;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{ [starter start:nil]; });
    [NSApp run];
}
