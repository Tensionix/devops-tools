using System;
using System.Linq;
using Avalonia;
using Avalonia.Controls;

namespace AudionDevOpsTools.Views;

/// <summary>
/// A row of switches that share its width equally - until a name does not fit its share: that
/// switch takes the width of its name, and the others share what is left. A band of four pages
/// stands as the sections over it do; a fifth page must not cut the name of its neighbour.
/// </summary>
public sealed class EvenRow : Panel
{
    public static readonly StyledProperty<double> SpacingProperty = AvaloniaProperty.Register<EvenRow, double>(nameof(Spacing));

    static EvenRow()
    {
        AffectsMeasure<EvenRow>(SpacingProperty);
    }

    public double Spacing
    {
        get => GetValue(SpacingProperty);
        set => SetValue(SpacingProperty, value);
    }

    protected override Size MeasureOverride(Size availableSize)
    {
        foreach (var child in Children)
            if (child.IsVisible) child.Measure(new Size(availableSize.Width, double.PositiveInfinity));
        return LayoutRows(availableSize.Width, arrange: false);
    }

    protected override Size ArrangeOverride(Size finalSize)
    {
        LayoutRows(finalSize.Width, arrange: true);
        return finalSize;
    }

    // Fit complete tabs on each line. Measure and arrange must agree on line breaks.
    Size LayoutRows(double width, bool arrange)
    {
        var shown = Children.Where(child => child.IsVisible).ToArray();
        var wants = shown.Select(child => Math.Min(width, child.DesiredSize.Width)).ToArray();
        double top = 0, widest = 0;
        for (int first = 0; first < shown.Length;)
        {
            int end = RowEnd(wants, first, width, Spacing);
            double height = 0;
            for (int i = first; i < end; i++) height = Math.Max(height, shown[i].DesiredSize.Height);
            if (first > 0) top += Spacing;
            double gaps = Spacing * (end - first - 1);
            if (arrange)
            {
                var widths = Shares(wants[first..end], width - gaps);
                double left = 0;
                for (int i = first; i < end; i++)
                {
                    shown[i].Arrange(new Rect(left, top, widths[i - first], height));
                    left += widths[i - first] + Spacing;
                }
            }
            else widest = Math.Max(widest, wants[first..end].Sum() + gaps);
            top += height;
            first = end;
        }
        return new Size(double.IsInfinity(width) ? widest : width, top);
    }

    internal static int RowEnd(double[] widths, int first, double room, double gap)
    {
        int end = first + 1;
        double used = widths[first];
        while (end < widths.Length && used + gap + widths[end] <= room) used += gap + widths[end++];
        return end;
    }

    /// <summary>
    /// Equal shares of the room; whoever wants more than a share is given what it wants, and the
    /// rest share what is left - again and again, until every share fits its owner.
    /// </summary>
    public static double[] Shares(double[] wants, double room)
    {
        var widths = new double[wants.Length];
        var settled = new bool[wants.Length];
        while (true)
        {
            int free = settled.Count(one => !one);
            if (free == 0) break;
            double share = Math.Max(0, (room - Enumerable.Range(0, wants.Length).Where(i => settled[i]).Sum(i => widths[i])) / free);
            bool grew = false;
            for (int i = 0; i < wants.Length; i++)
                if (!settled[i] && wants[i] > share) { settled[i] = true; widths[i] = wants[i]; grew = true; }
            if (grew) continue;
            for (int i = 0; i < wants.Length; i++)
                if (!settled[i]) widths[i] = share;
            break;
        }
        return widths;
    }
}
