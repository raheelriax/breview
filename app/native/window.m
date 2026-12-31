#import <AppKit/AppKit.h>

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
