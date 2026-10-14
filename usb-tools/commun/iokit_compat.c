/*
 * iokit_compat.dylib - rend efk_usb.dylib (Sweetlight V9) chargeable sur macOS 10.15 Catalina.
 *
 * efk_usb.dylib importe IOMainPort, apparu dans IOKit avec macOS 12 (avant : IOMasterPort, meme
 * signature). Sur Catalina le symbole manque, dlopen echoue et Sweetlight affiche "usb library not
 * available". C'est le SEUL symbole manquant (verifie contre les .tbd du SDK 10.15 pour l'app,
 * efk_hardware.dylib et efk_usb.dylib).
 *
 * preparer-cle-usb.command relie efk_usb.dylib a cette lib a la place d'IOKit
 * (install_name_tool -change) ; elle definit IOMainPort et re-exporte tout IOKit, donc les autres
 * fonctions IO* sont trouvees comme avant.
 */
#include <IOKit/IOKitLib.h>

#pragma clang diagnostic ignored "-Wdeprecated-declarations"

__attribute__((visibility("default")))
kern_return_t IOMainPort(mach_port_t bootstrapPort, mach_port_t *mainPort)
{
    return IOMasterPort(bootstrapPort, mainPort);
}
