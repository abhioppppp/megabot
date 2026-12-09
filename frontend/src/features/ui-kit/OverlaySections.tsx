import { FileText, MessageSquarePlus, PanelRight, Settings, Trash2, Upload } from 'lucide-react'

import { Button } from '@/components/kit/Button'
import { Shortcut } from '@/components/kit/Shortcut'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandSeparator, CommandShortcut } from '@/components/ui/command'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { HoverCard, HoverCardContent, HoverCardTrigger } from '@/components/ui/hover-card'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from '@/components/ui/sheet'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { KitSection } from '@/features/ui-kit/StateGrid'

function ConfirmDeleteDemo() {
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button variant="danger" size="sm">
          <Trash2 aria-hidden="true" />
          Delete chat
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete this chat?</AlertDialogTitle>
          <AlertDialogDescription>The messages and their traces are removed for good.</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction>Delete</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

export function OverlaysSection() {
  return (
    <KitSection id="overlays" title="Overlays" description="Focus moves into each overlay, is trapped while it is open, and returns to the trigger on close.">
      <div className="flex flex-wrap items-center gap-3">
        <Dialog>
          <DialogTrigger asChild>
            <Button size="sm">Open dialog</Button>
          </DialogTrigger>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Keyboard shortcuts</DialogTitle>
              <DialogDescription>Press ? anywhere to open this list.</DialogDescription>
            </DialogHeader>
            <div className="flex items-center justify-between text-sm">
              Command palette <Shortcut keys={['Mod', 'K']} />
            </div>
          </DialogContent>
        </Dialog>
        <ConfirmDeleteDemo />
        <Popover>
          <PopoverTrigger asChild>
            <Button size="sm" variant="outline">Popover</Button>
          </PopoverTrigger>
          <PopoverContent className="text-xs text-muted-foreground">API ok · Database ok · Vector ok · MCP disabled</PopoverContent>
        </Popover>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button size="sm" variant="outline">Menu</Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent>
            <DropdownMenuLabel>Chat</DropdownMenuLabel>
            <DropdownMenuItem>Rename</DropdownMenuItem>
            <DropdownMenuItem>Pin</DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem variant="destructive">Delete</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button size="sm" variant="ghost">Tooltip</Button>
          </TooltipTrigger>
          <TooltipContent>Toggle the trace panel</TooltipContent>
        </Tooltip>
        <HoverCard openDelay={150}>
          <HoverCardTrigger asChild>
            <Button size="sm" variant="link">[1] handbook.pdf</Button>
          </HoverCardTrigger>
          <HoverCardContent className="grid gap-1 text-xs">
            <span className="font-medium text-foreground">handbook.pdf · page 4</span>
            <span className="text-muted-foreground">Employees accrue 1.5 days of paid leave per month.</span>
          </HoverCardContent>
        </HoverCard>
        <Sheet>
          <SheetTrigger asChild>
            <Button size="sm" variant="outline">Sheet</Button>
          </SheetTrigger>
          <SheetContent>
            <SheetHeader>
              <SheetTitle>Documents</SheetTitle>
              <SheetDescription>Manage uploads without leaving the chat.</SheetDescription>
            </SheetHeader>
          </SheetContent>
        </Sheet>
      </div>
      <Command className="max-w-md rounded-xl border border-glass-border">
        <CommandInput placeholder="Type a command or search" />
        <CommandList>
          <CommandEmpty>No results.</CommandEmpty>
          <CommandGroup heading="Actions">
            <CommandItem>
              <MessageSquarePlus aria-hidden="true" />
              New chat
              <CommandShortcut>Ctrl+Shift+O</CommandShortcut>
            </CommandItem>
            <CommandItem>
              <Upload aria-hidden="true" />
              Upload document
            </CommandItem>
            <CommandItem>
              <PanelRight aria-hidden="true" />
              Toggle trace panel
              <CommandShortcut>Ctrl+.</CommandShortcut>
            </CommandItem>
          </CommandGroup>
          <CommandSeparator />
          <CommandGroup heading="Go to">
            <CommandItem>
              <FileText aria-hidden="true" />
              handbook.pdf
            </CommandItem>
            <CommandItem>
              <Settings aria-hidden="true" />
              Settings
            </CommandItem>
          </CommandGroup>
        </CommandList>
      </Command>
    </KitSection>
  )
}
