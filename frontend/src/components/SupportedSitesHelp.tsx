import { CircleHelp } from 'lucide-react';

import { Button } from '@/components/ui/button';
import {
  Popover,
  PopoverContent,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from '@/components/ui/popover';
import { supportedAdapters } from '@/lib/supportedAdapters';

export function SupportedSitesHelp() {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          className="size-8 rounded-full text-muted-foreground hover:text-foreground"
          aria-label="Sites supportés"
        >
          <CircleHelp className="size-5" aria-hidden />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-80">
        <PopoverHeader>
          <PopoverTitle>Sites supportés</PopoverTitle>
        </PopoverHeader>
        <ul className="mt-3 space-y-3">
          {supportedAdapters.map((adapter) => (
            <li key={adapter.id} className="space-y-1">
              <p className="text-sm font-medium text-foreground">{adapter.name}</p>
              <p className="break-all font-mono text-xs text-muted-foreground">
                {adapter.exampleUrl}
              </p>
            </li>
          ))}
        </ul>
      </PopoverContent>
    </Popover>
  );
}